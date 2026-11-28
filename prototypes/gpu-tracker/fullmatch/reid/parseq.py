"""PARSeq scene-text recognition, inference only: the shirt-number reader of Player Identity V2 (reid/jersey.py).

Origin and licence. The model is PARSeq ("Scene Text Recognition with Permuted Autoregressive Sequence Models",
Bautista and Atienza, ECCV 2022), from github.com/baudm/parseq at commit 1902db043c029a7e03a3818c616c06600af574be:
strhub/models/parseq/model.py, strhub/models/parseq/modules.py and the tokenizer of strhub/data/utils.py.

    Scene Text Recognition Model Hub
    Copyright 2022 Darwin Bautista

    Licensed under the Apache License, Version 2.0 (the "License"); you may not use this file except in compliance
    with the License. You may obtain a copy of the License at https://www.apache.org/licenses/LICENSE-2.0 (a copy is
    in PARSEQ_LICENSE next to this file). Unless required by applicable law or agreed to in writing, software
    distributed under the License is distributed on an "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND,
    either express or implied. See the License for the specific language governing permissions and limitations under
    the License.

Changes made here (2026-11-21):
- inference only: no training, permutation masks or Lightning wrapper;
- the encoder is a plain PyTorch Vision Transformer with the parameter names of timm's VisionTransformer, so the
  released weights load without timm. Checked against the original code (timm 1.0.20) on the same images: the same
  readings and the same logits to float precision (tools/jersey_bench.py verify);
- number_probs(): the probability of every shirt number 1-99 under the model, for reid/jersey.py.

The weights are the authors' released 'parseq' checkpoint (WEIGHTS below: the GitHub release v1.0.0, Apache-2.0 like
the code). They were trained on public scene-text datasets; nothing here was trained on football.
"""
import copy
import hashlib
import math
import string
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

WEIGHTS = {
    'file': 'parseq-bb5792a6.pt',
    'url': 'https://github.com/baudm/parseq/releases/download/v1.0.0/parseq-bb5792a6.pt',
    'bytes': 95392675,
    'sha256': 'bb5792a68e367476abca029cbf8699abc805f3d3dc7e57aae45c8ec4f7b7cd00',
    'license': 'Apache-2.0',
    'source': 'https://github.com/baudm/parseq',
}
MODELS = Path(__file__).resolve().parents[2]/'models'
# the released model's configuration (configs/main.yaml, configs/model/parseq.yaml, configs/charset/94_full.yaml)
CHARSET = string.digits+string.ascii_lowercase+string.ascii_uppercase+string.punctuation
IMG_SIZE = (32, 128)
PATCH = (4, 8)
EMBED_DIM, ENC_HEADS, ENC_MLP, ENC_DEPTH = 384, 6, 4, 12
DEC_HEADS, DEC_MLP, DEC_DEPTH = 12, 4, 1
MAX_LABEL = 25
REFINE_ITERS = 1
EOS, BOS, PAD = 0, len(CHARSET)+1, len(CHARSET)+2       # token ids: [E], the 94 characters, [B], [P]
NUM_TOKENS = len(CHARSET)+3


def digit_id(d):
    """The token id of the digit d (0-9)."""
    return 1+int(d)


class _PatchEmbed(nn.Module):
    def __init__(self, patch, dim):
        super().__init__()
        self.proj = nn.Conv2d(3, dim, kernel_size=patch, stride=patch)

    def forward(self, x):
        return self.proj(x).flatten(2).transpose(1, 2)


class _Attention(nn.Module):
    def __init__(self, dim, heads):
        super().__init__()
        self.heads = heads
        self.qkv = nn.Linear(dim, dim*3)
        self.proj = nn.Linear(dim, dim)

    def forward(self, x):
        B, N, C = x.shape
        q, k, v = self.qkv(x).reshape(B, N, 3, self.heads, C//self.heads).permute(2, 0, 3, 1, 4).unbind(0)
        x = F.scaled_dot_product_attention(q, k, v)
        return self.proj(x.transpose(1, 2).reshape(B, N, C))


class _Mlp(nn.Module):
    def __init__(self, dim, hidden):
        super().__init__()
        self.fc1 = nn.Linear(dim, hidden)
        self.act = nn.GELU()
        self.fc2 = nn.Linear(hidden, dim)

    def forward(self, x):
        return self.fc2(self.act(self.fc1(x)))


class _Block(nn.Module):
    def __init__(self, dim, heads, mlp_ratio):
        super().__init__()
        self.norm1 = nn.LayerNorm(dim, eps=1e-6)
        self.attn = _Attention(dim, heads)
        self.norm2 = nn.LayerNorm(dim, eps=1e-6)
        self.mlp = _Mlp(dim, dim*mlp_ratio)

    def forward(self, x):
        x = x+self.attn(self.norm1(x))
        return x+self.mlp(self.norm2(x))


class Encoder(nn.Module):
    """timm's VisionTransformer as PARSeq configures it (no class token, no head, all tokens out)."""

    def __init__(self, img_size, patch, dim, depth, heads, mlp_ratio):
        super().__init__()
        self.patch_embed = _PatchEmbed(patch, dim)
        self.pos_embed = nn.Parameter(torch.zeros(1, (img_size[0]//patch[0])*(img_size[1]//patch[1]), dim))
        self.blocks = nn.Sequential(*[_Block(dim, heads, mlp_ratio) for _ in range(depth)])
        self.norm = nn.LayerNorm(dim, eps=1e-6)

    def forward(self, x):
        return self.norm(self.blocks(self.patch_embed(x)+self.pos_embed))


class DecoderLayer(nn.Module):
    """A pre-LN Transformer decoder layer with two-stream attention (XLNet), as in PARSeq."""

    def __init__(self, d_model, nhead, dim_feedforward, dropout=0.1, layer_norm_eps=1e-5):
        super().__init__()
        self.self_attn = nn.MultiheadAttention(d_model, nhead, dropout=dropout, batch_first=True)
        self.cross_attn = nn.MultiheadAttention(d_model, nhead, dropout=dropout, batch_first=True)
        self.linear1 = nn.Linear(d_model, dim_feedforward)
        self.dropout = nn.Dropout(dropout)
        self.linear2 = nn.Linear(dim_feedforward, d_model)
        self.norm1 = nn.LayerNorm(d_model, eps=layer_norm_eps)
        self.norm2 = nn.LayerNorm(d_model, eps=layer_norm_eps)
        self.norm_q = nn.LayerNorm(d_model, eps=layer_norm_eps)
        self.norm_c = nn.LayerNorm(d_model, eps=layer_norm_eps)
        self.dropout1 = nn.Dropout(dropout)
        self.dropout2 = nn.Dropout(dropout)
        self.dropout3 = nn.Dropout(dropout)

    def forward_stream(self, tgt, tgt_norm, tgt_kv, memory, tgt_mask, tgt_key_padding_mask):
        tgt2 = self.self_attn(tgt_norm, tgt_kv, tgt_kv, attn_mask=tgt_mask, key_padding_mask=tgt_key_padding_mask)[0]
        tgt = tgt+self.dropout1(tgt2)
        tgt2 = self.cross_attn(self.norm1(tgt), memory, memory)[0]
        tgt = tgt+self.dropout2(tgt2)
        tgt2 = self.linear2(self.dropout(F.gelu(self.linear1(self.norm2(tgt)))))
        return tgt+self.dropout3(tgt2)

    def forward(self, query, content, memory, query_mask=None, content_mask=None, content_key_padding_mask=None,
                update_content=True):
        query_norm = self.norm_q(query)
        content_norm = self.norm_c(content)
        query = self.forward_stream(query, query_norm, content_norm, memory, query_mask, content_key_padding_mask)
        if update_content:
            content = self.forward_stream(content, content_norm, content_norm, memory, content_mask,
                                          content_key_padding_mask)
        return query, content


class Decoder(nn.Module):
    def __init__(self, layer, num_layers, norm):
        super().__init__()
        self.layers = nn.ModuleList([copy.deepcopy(layer) for _ in range(num_layers)])
        self.norm = norm

    def forward(self, query, content, memory, query_mask=None, content_mask=None, content_key_padding_mask=None):
        for i, mod in enumerate(self.layers):
            query, content = mod(query, content, memory, query_mask, content_mask, content_key_padding_mask,
                                 update_content=i != len(self.layers)-1)
        return self.norm(query)


class TokenEmbedding(nn.Module):
    def __init__(self, charset_size, embed_dim):
        super().__init__()
        self.embedding = nn.Embedding(charset_size, embed_dim)
        self.embed_dim = embed_dim

    def forward(self, tokens):
        return math.sqrt(self.embed_dim)*self.embedding(tokens)


class PARSeq(nn.Module):
    def __init__(self):
        super().__init__()
        self.encoder = Encoder(IMG_SIZE, PATCH, EMBED_DIM, ENC_DEPTH, ENC_HEADS, ENC_MLP)
        self.decoder = Decoder(DecoderLayer(EMBED_DIM, DEC_HEADS, EMBED_DIM*DEC_MLP), DEC_DEPTH, nn.LayerNorm(EMBED_DIM))
        self.head = nn.Linear(EMBED_DIM, NUM_TOKENS-2)        # neither [B] nor [P] is predicted
        self.text_embed = TokenEmbedding(NUM_TOKENS, EMBED_DIM)
        self.pos_queries = nn.Parameter(torch.zeros(1, MAX_LABEL+1, EMBED_DIM))
        self.dropout = nn.Dropout(0.1)

    def decode(self, tgt, memory, tgt_mask=None, tgt_padding_mask=None, tgt_query=None, tgt_query_mask=None):
        N, L = tgt.shape
        null_ctx = self.text_embed(tgt[:, :1])               # [B] is the null context: no position for it
        tgt_emb = self.pos_queries[:, :L-1]+self.text_embed(tgt[:, 1:])
        tgt_emb = self.dropout(torch.cat([null_ctx, tgt_emb], dim=1))
        if tgt_query is None:
            tgt_query = self.pos_queries[:, :L].expand(N, -1, -1)
        tgt_query = self.dropout(tgt_query)
        return self.decoder(tgt_query, tgt_emb, memory, tgt_query_mask, tgt_mask, tgt_padding_mask)

    def forward(self, images, max_length=None):
        """The released model's reading (autoregressive greedy decoding and one cloze refinement): logits (N, L, 95)."""
        testing = max_length is None
        max_length = MAX_LABEL if max_length is None else min(max_length, MAX_LABEL)
        bs, dev = images.shape[0], images.device
        num_steps = max_length+1
        memory = self.encoder(images)
        pos_queries = self.pos_queries[:, :num_steps].expand(bs, -1, -1)
        tgt_mask = query_mask = torch.triu(torch.ones((num_steps, num_steps), dtype=torch.bool, device=dev), 1)
        tgt_in = torch.full((bs, num_steps), PAD, dtype=torch.long, device=dev)
        tgt_in[:, 0] = BOS
        logits = []
        for i in range(num_steps):
            j = i+1
            tgt_out = self.decode(tgt_in[:, :j], memory, tgt_mask[:j, :j], tgt_query=pos_queries[:, i:j],
                                  tgt_query_mask=query_mask[i:j, :j])
            p_i = self.head(tgt_out)
            logits.append(p_i)
            if j < num_steps:
                tgt_in[:, j] = p_i[:, 0].argmax(-1)
                if testing and (tgt_in == EOS).any(dim=-1).all():
                    break
        logits = torch.cat(logits, dim=1)
        if REFINE_ITERS:
            query_mask[torch.triu(torch.ones(num_steps, num_steps, dtype=torch.bool, device=dev), 2)] = 0
            bos = torch.full((bs, 1), BOS, dtype=torch.long, device=dev)
            for _ in range(REFINE_ITERS):
                tgt_in = torch.cat([bos, logits[:, :-1].argmax(-1)], dim=1)
                tgt_padding_mask = (tgt_in == EOS).int().cumsum(-1) > 0
                tgt_out = self.decode(tgt_in, memory, tgt_mask, tgt_padding_mask, pos_queries,
                                      query_mask[:, :tgt_in.shape[1]])
                logits = self.head(tgt_out)
        return logits

    def number_probs(self, images, top=4):
        """(N, 100) float64: column n = P(the image reads as the number n, nothing more), n = 1..99, scored under
        the model's left-to-right reading with teacher forcing (first character, then the next given it, then the
        end); column 0 = 1 - their sum (no number: other text, a longer string, nothing legible). Only the `top` most
        likely first digits and, after each, the `top` most likely second digits are scored (the rest is far below
        any number worth reading)."""
        dev = images.device
        N = images.shape[0]
        memory = self.encoder(images)
        steps = 3
        pos_queries = self.pos_queries[:, :steps]
        tgt_mask = query_mask = torch.triu(torch.ones((steps, steps), dtype=torch.bool, device=dev), 1)

        def step(prefix, mem):
            j = prefix.shape[1]
            out = self.decode(prefix, mem, tgt_mask[:j, :j], tgt_query=pos_queries[:, j-1:j].expand(len(prefix), -1, -1),
                              tgt_query_mask=query_mask[j-1:j, :j])
            return self.head(out)[:, 0].float().softmax(-1)           # (n, 95)
        p1 = step(torch.full((N, 1), BOS, dtype=torch.long, device=dev), memory)
        digits = torch.tensor([digit_id(d) for d in range(10)], device=dev)
        first = p1[:, digits[1:]]                                      # first digit 1-9
        k1 = first.topk(min(top, 9), dim=1)
        d1 = k1.indices+1                                             # (N, k)
        rows = torch.arange(N, device=dev).repeat_interleave(d1.shape[1])
        pre2 = torch.stack([torch.full_like(d1.reshape(-1), BOS), digits[d1.reshape(-1)]], 1)
        p2 = step(pre2, memory[rows])                                 # (N*k, 95)
        out = torch.zeros((N, 100), dtype=torch.float64, device=dev)
        pd1 = k1.values.reshape(-1).double()
        single = pd1*p2[:, EOS].double()
        out.index_put_((rows, d1.reshape(-1)), single, accumulate=True)
        second = p2[:, digits]                                        # (N*k, 10)
        k2 = second.topk(min(top, 10), dim=1)
        rows2 = rows.repeat_interleave(k2.indices.shape[1])
        dd1 = d1.reshape(-1).repeat_interleave(k2.indices.shape[1])
        dd2 = k2.indices.reshape(-1)
        pre3 = torch.stack([torch.full_like(dd1, BOS), digits[dd1], digits[dd2]], 1)
        p3 = step(pre3, memory[rows2])
        both = pd1.repeat_interleave(k2.indices.shape[1])*k2.values.reshape(-1).double()*p3[:, EOS].double()
        out.index_put_((rows2, dd1*10+dd2), both, accumulate=True)
        out[:, 0] = (1.0-out[:, 1:].sum(1)).clamp(min=0.0)
        return out


def text(logits):
    """[(string, probability)] of the model's readings: greedy, cut at the first [E] (its probability included)."""
    probs = logits.float().softmax(-1)
    out = []
    for dist in probs:
        p, ids = dist.max(-1)
        ids = ids.tolist()
        end = ids.index(EOS) if EOS in ids else len(ids)
        chars = ''.join(CHARSET[i-1] for i in ids[:end])
        out.append((chars, float(p[:end+1].prod())))
    return out


def weights_path(download=True):
    """The checkpoint in models/, fetched from the release when missing (size and sha256 checked before it is
    kept), or None when it is missing and download is off or fails."""
    target = MODELS/WEIGHTS['file']

    def valid(path):
        if not path.is_file() or path.stat().st_size != WEIGHTS['bytes']:
            return False
        with path.open('rb') as fh:
            return hashlib.file_digest(fh, 'sha256').hexdigest() == WEIGHTS['sha256']
    if valid(target):
        return target
    if not download:
        return None
    from urllib.request import Request, urlopen
    target.parent.mkdir(exist_ok=True)
    part = target.with_suffix('.part')
    try:
        with urlopen(Request(WEIGHTS['url'], headers={'User-Agent': 'PitchIQ-local-prototype'}), timeout=120) as r:
            with part.open('wb') as out:
                while chunk := r.read(1 << 20):
                    out.write(chunk)
        if not valid(part):
            part.unlink(missing_ok=True)
            return None
        part.replace(target)
    except OSError:
        part.unlink(missing_ok=True)
        return None
    return target


def load(path=None, device=None):
    """The model in eval mode on device (default: CUDA when present), from path (default: weights_path())."""
    path = Path(path) if path else weights_path()
    if path is None:
        raise FileNotFoundError(f"the PARSeq weights {WEIGHTS['file']} are not in {MODELS}")
    model = PARSeq()
    state = torch.load(path, map_location='cpu', weights_only=True)
    model.load_state_dict(state, strict=True)
    device = torch.device(device or ('cuda' if torch.cuda.is_available() else 'cpu'))
    return model.eval().to(device)


def to_batch(images_rgb, device):
    """A batch of the model's inputs from RGB uint8 images (any sizes): each resized to 32 x 128 (bicubic; area when
    shrinking), scaled to [-1, 1] as in training (T.Normalize(0.5, 0.5))."""
    import cv2
    out = np.empty((len(images_rgb), 3, IMG_SIZE[0], IMG_SIZE[1]), np.float32)
    for k, im in enumerate(images_rgb):
        shrink = im.shape[0] > IMG_SIZE[0] and im.shape[1] > IMG_SIZE[1]
        r = cv2.resize(im, (IMG_SIZE[1], IMG_SIZE[0]), interpolation=cv2.INTER_AREA if shrink else cv2.INTER_CUBIC)
        out[k] = r.transpose(2, 0, 1)
    t = torch.from_numpy(out).to(device)
    return t.div_(127.5).sub_(1.0)

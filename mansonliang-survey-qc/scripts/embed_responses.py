"""Pinned local multilingual embeddings. No remote inference or silent truncation."""
import argparse
import hashlib
import json
import os
from pathlib import Path

MODEL_LOCK = Path(__file__).resolve().parents[1] / 'assets/tool-model-lock.json'
REQUIRED = ('response_id', 'respondent_key', 'comparison_group', 'question_id',
            'question_text', 'language', 'answer_text', 'source_ref')


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def check_records(data):
    rows = data.get('records')
    if not isinstance(rows, list) or not rows:
        raise ValueError('nonempty records array required')
    ids = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('each record must be an object')
        for key in REQUIRED:
            if not isinstance(row.get(key), str) or (key != 'answer_text' and not row[key].strip()):
                raise ValueError(key + ' required')
        if row['response_id'] in ids:
            raise ValueError('duplicate response_id')
        ids.add(row['response_id'])
        if len(row['answer_text']) > 500000:
            raise ValueError('answer exceeds 500000 characters; partition explicitly')
        if any(k.startswith('embedding') for k in row):
            raise ValueError('input already contains embeddings; use original records to avoid stale metadata')
    return rows


def chunks(ids, width, max_chunks):
    if width < 1 or max_chunks < 1:
        raise ValueError('invalid chunk limits')
    count = (len(ids) + width - 1) // width
    if count > max_chunks:
        raise ValueError(f'{count} chunks exceed limit {max_chunks}; no truncation performed')
    return [(start, min(start + width, len(ids)), ids[start:start + width])
            for start in range(0, len(ids), width)]


def verify_model(lock_path, model_dir):
    lock_path = Path(lock_path)
    lock = json.loads(lock_path.read_text())
    model_path = Path(model_dir).resolve(strict=True)
    for entry in lock['files']:
        path = (model_path / entry['path']).resolve()
        if not path.is_file() or digest(path) != entry['sha256']:
            raise ValueError('model file checksum/path mismatch: ' + entry['path'])
    if not any(f['path'] == 'model.safetensors' for f in lock['files']):
        raise ValueError('safetensors weights required')
    return lock, model_path


def load_model(model_dir):
    # Set before importing HF/transformers. No global cache or implicit credentials.
    for key, value in {'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1',
                       'HF_HUB_DISABLE_IMPLICIT_TOKEN': '1', 'HF_HUB_DISABLE_TELEMETRY': '1',
                       'DO_NOT_TRACK': '1', 'TOKENIZERS_PARALLELISM': 'false'}.items():
        os.environ[key] = value
    lock, path = verify_model(MODEL_LOCK, model_dir)
    import torch
    from sentence_transformers import SentenceTransformer
    torch.set_num_threads(4)
    model = SentenceTransformer(str(path), device='cpu', local_files_only=True,
                                trust_remote_code=False, token=False,
                                model_kwargs={'use_safetensors': True})
    model.eval()
    return model, lock


def embed(data, model, lock, batch_size=16, max_chunks=128):
    rows = check_records(data)
    if batch_size < 1 or batch_size > 256:
        raise ValueError('batch_size must be 1..256')
    import numpy as np
    import torch
    tokenizer = model.tokenizer
    width = int(model.max_seq_length) - tokenizer.num_special_tokens_to_add(pair=False)
    jobs, spans, excluded = [], {}, []
    for row in rows:
        if not row['answer_text'].strip():
            excluded.append({'record': row, 'reason': 'blank_answer', 'semantic_review': 'not_assessed'})
            continue
        ids = tokenizer.encode(row['answer_text'], add_special_tokens=False, truncation=False)
        if not ids:
            excluded.append({'record': row, 'reason': 'no_tokens', 'semantic_review': 'not_assessed'})
            continue
        spans[row['response_id']] = []
        planned = chunks(ids, width, max_chunks)
        encoded = tokenizer(row['answer_text'], truncation=True, max_length=model.max_seq_length,
                            stride=0, return_overflowing_tokens=True,
                            return_special_tokens_mask=True, return_attention_mask=True)
        restored = []
        if len(encoded['input_ids']) != len(planned):
            raise ValueError('overflow chunk count mismatch; full coverage cannot be verified')
        for i, (start, end, segment) in enumerate(planned):
            actual = [token for token, special in zip(encoded['input_ids'][i], encoded['special_tokens_mask'][i]) if not special]
            if actual != segment:
                raise ValueError('token coverage mismatch; refusing partial embeddings')
            restored.extend(actual)
            features = {key: encoded[key][i] for key in ('input_ids', 'attention_mask', 'token_type_ids') if key in encoded}
            if len(features['input_ids']) > model.max_seq_length:
                raise ValueError('tokenizer exceeded model limit')
            jobs.append((row['response_id'], start, end, features))
        if restored != ids:
            raise ValueError('token loss during chunking')
    for i in range(0, len(jobs), batch_size):
        batch = jobs[i:i + batch_size]
        features = tokenizer.pad([j[3] for j in batch], padding=True, return_tensors='pt')
        with torch.inference_mode():
            values = model(dict(features))['sentence_embedding']
            vectors = torch.nn.functional.normalize(values, p=2, dim=1).cpu().numpy()
        for (rid, start, end, _), vector in zip(batch, vectors):
            if not np.isfinite(vector).all() or np.linalg.norm(vector) == 0:
                raise ValueError('invalid model output')
            spans[rid].append({'token_start': start, 'token_end': end, 'embedding': vector.tolist()})
    output = []
    for row in rows:
        if row['response_id'] not in spans:
            continue
        parts = spans[row['response_id']]
        weights = [s['token_end'] - s['token_start'] for s in parts]
        aggregate = np.average(np.array([s['embedding'] for s in parts]), axis=0, weights=weights)
        norm = np.linalg.norm(aggregate)
        if not np.isfinite(norm) or norm == 0:
            raise ValueError('invalid aggregate vector')
        output.append({**row, 'embedding': (aggregate / norm).tolist(),
                       'embedding_text_sha256': hashlib.sha256(row['answer_text'].encode()).hexdigest(),
                       'embedding_chunks': parts, 'embedding_token_count': sum(weights),
                       'embedding_chunked': len(parts) > 1})
    import importlib.metadata as metadata
    return {'records': output, 'not_embedded': excluded,
            'embedding_metadata': {'model_id': lock['model_id'], 'revision': lock['revision'],
                'preprocessing': 'original text tokenized; nonoverlapping full-coverage token chunks; token-weighted normalized mean',
                'dimension': len(output[0]['embedding']) if output else None,
                'model_max_seq_length': model.max_seq_length, 'chunk_content_tokens': width,
                'runtime': {k: metadata.version(k) for k in ('sentence-transformers', 'transformers', 'torch')},
                'device': 'cpu', 'offline': True, 'model_files_verified': True},
            'coverage': {'input_records': len(rows), 'embedded_records': len(output),
                         'not_embedded_records': len(excluded), 'chunks': len(jobs),
                         'silently_truncated_records': 0},
            'semantic_review': 'not_assessed', 'limitation': 'Chunk averaging can dilute local negation or contradictions; inspect original text and chunk vectors.'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('input'); p.add_argument('output')
    p.add_argument('--model-dir', type=Path, required=True)
    p.add_argument('--batch-size', type=int, default=16)
    p.add_argument('--max-chunks', type=int, default=128)
    args = p.parse_args()
    if Path(args.output).exists():
        raise FileExistsError(args.output)
    raw = Path(args.input).read_bytes()
    data = json.loads(raw)
    check_records(data)
    model, lock = load_model(args.model_dir)
    result = embed(data, model, lock, args.batch_size, args.max_chunks)
    result['input_sha256'] = hashlib.sha256(raw).hexdigest()
    with Path(args.output).open('x', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, allow_nan=False); f.write('\n')
    print(json.dumps(result['coverage']))


if __name__ == '__main__':
    main()

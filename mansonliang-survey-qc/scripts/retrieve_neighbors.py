"""Bounded-memory grouped nearest-neighbor candidates, never automatic QC decisions."""
import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path


def retrieve(data, top_k=5, threshold=None, block_size=128, max_comparisons=10000000):
    import numpy as np
    if top_k < 1 or top_k > 100 or block_size < 1 or block_size > 1024:
        raise ValueError('top_k must be 1..100, block_size 1..1024')
    if threshold is not None and (not math.isfinite(threshold) or not -1 <= threshold <= 1):
        raise ValueError('invalid threshold')
    if max_comparisons < 1:
        raise ValueError('positive comparison budget required')
    rows = data.get('records')
    meta = data.get('embedding_metadata', {})
    if not isinstance(rows, list) or not rows:
        raise ValueError('no embedded records')
    if not all(isinstance(meta.get(k), str) and meta[k] for k in ('model_id', 'revision', 'preprocessing')):
        raise ValueError('embedding provenance required')
    ids, groups, vectors, dim = set(), defaultdict(list), [], None
    for i, row in enumerate(rows):
        for key in ('response_id', 'respondent_key', 'comparison_group', 'question_id', 'question_text',
                    'answer_text', 'language', 'source_ref'):
            if not isinstance(row.get(key), str) or not row[key].strip():
                raise ValueError(key + ' required and nonblank')
        rid = row['response_id']
        if rid in ids:
            raise ValueError('duplicate response_id')
        ids.add(rid)
        if row.get('embedding_text_sha256') != hashlib.sha256(row['answer_text'].encode()).hexdigest():
            raise ValueError('embedding text hash mismatch')
        raw_vector = row.get('embedding')
        if not isinstance(raw_vector, list) or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in raw_vector):
            raise ValueError('numeric vector array required')
        vector = np.asarray(raw_vector, dtype=np.float64)
        if vector.ndim != 1 or vector.size == 0 or not np.isfinite(vector).all():
            raise ValueError('invalid vector')
        if dim is not None and vector.size != dim:
            raise ValueError('inconsistent dimensions')
        dim = vector.size
        norm = np.linalg.norm(vector)
        if not np.isfinite(norm) or norm == 0:
            raise ValueError('invalid vector norm')
        vectors.append(vector / norm)
        groups[row['comparison_group']].append(i)
    comparisons = sum(len(g) * len(g) for g in groups.values())
    if comparisons > max_comparisons:
        raise ValueError(f'{comparisons} directed comparisons exceed budget; partition explicitly')
    matrix = np.asarray(vectors)
    pairs = {}
    isolated = []
    for group, indices in groups.items():
        if len(indices) == 1:
            isolated.append(rows[indices[0]]['response_id'])
            continue
        group_vectors = matrix[indices]
        for start in range(0, len(indices), block_size):
            scores = np.clip(group_vectors[start:start + block_size] @ group_vectors.T, -1, 1)
            for offset, values in enumerate(scores):
                local = start + offset
                values[local] = -np.inf
                # Stable ordering for equal scores is tied to original record order.
                ranked = np.argsort(-values, kind='stable')[:min(top_k, len(indices)-1)]
                for rank, neighbor in enumerate(ranked, 1):
                    score = float(values[neighbor])
                    if threshold is not None and score < threshold:
                        continue
                    a, b = sorted([indices[local], indices[neighbor]])
                    key = (a, b)
                    if key not in pairs:
                        def evidence(r):
                            return {k: r[k] for k in ('response_id', 'respondent_key', 'question_id',
                                'question_text', 'answer_text', 'language', 'source_ref')}
                        pairs[key] = {'left': evidence(rows[a]), 'right': evidence(rows[b]),
                            'similarity': score, 'comparison_group': group, 'retrieved_by': [],
                            'cross_language': rows[a]['language'] != rows[b]['language'],
                            'same_respondent': rows[a]['respondent_key'] == rows[b]['respondent_key'],
                            'semantic_review': 'not_assessed', 'disposition': 'not_assessed'}
                    pairs[key]['retrieved_by'].append({'response_id': rows[indices[local]]['response_id'], 'rank': rank})
    return {'embedding_metadata': meta, 'records': len(rows), 'top_k': top_k, 'threshold': threshold,
            'threshold_calibrated': False, 'directed_comparisons_including_self': comparisons,
            'singleton_group_records': isolated, 'upstream_coverage': data.get('coverage'),
            'pairs': sorted(pairs.values(), key=lambda p: -p['similarity']),
            'scope': 'Top-k candidate retrieval within declared groups, not exhaustive duplicate detection or QC approval. Similarity can be high for negated or contradictory statements.'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('input'); p.add_argument('output')
    p.add_argument('--top-k', type=int, default=5)
    p.add_argument('--threshold', type=float)
    p.add_argument('--block-size', type=int, default=128)
    p.add_argument('--max-comparisons', type=int, default=10000000)
    args = p.parse_args()
    if Path(args.output).exists():
        raise FileExistsError(args.output)
    raw = Path(args.input).read_bytes()
    result = retrieve(json.loads(raw), args.top_k, args.threshold, args.block_size, args.max_comparisons)
    result['input_sha256'] = hashlib.sha256(raw).hexdigest()
    with Path(args.output).open('x', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2, allow_nan=False); f.write('\n')
    print(json.dumps({'records': result['records'], 'pairs': len(result['pairs'])}))


if __name__ == '__main__':
    main()

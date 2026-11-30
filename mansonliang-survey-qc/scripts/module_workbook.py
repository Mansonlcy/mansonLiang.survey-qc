"""Build a separate seven-sheet QC delivery from a version-bound, frozen review."""
import argparse
from collections import Counter, defaultdict
import csv
from itertools import zip_longest
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from survey_qc import REQUIRED, digest, fingerprint, index, read, required, table
from workbook import insist, key_for, textval, col
from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

MODULES = {
    'recall': '品牌无提示', 'survey': '问卷开放题',
    'interview': '访谈开放题', 'comparison': '访谈与问卷对照',
}
TIMING = 'QC时间'
FINAL = 'RE反馈'


def literal(ws, value):
    cell = WriteOnlyCell(ws, value=value)
    if isinstance(value, str):
        insist(len(value) <= 32767, 'Text exceeds Excel limit; keep the detailed evidence in the review ledger')
        cell.data_type = 's'
    return cell


def delivery_sheet(wb, name, columns):
    ws = wb.create_sheet(name)
    ws.freeze_panes = 'C2'
    header = []
    for n, (label, width) in enumerate(columns, 1):
        c = literal(ws, label)
        c.font = Font(name='Calibri', color='FFFFFF', bold=True)
        c.fill = PatternFill('solid', fgColor='2D5464')
        c.alignment = Alignment(vertical='center', wrap_text=True)
        header.append(c)
        ws.column_dimensions[get_column_letter(n)].width = width
    ws.append(header)
    return ws


def append_row(ws, values):
    cells = [literal(ws, value) for value in values]
    for c in cells:
        c.alignment = Alignment(vertical='top', wrap_text=True)
    ws.append(cells)


def validate_mapping(cfg):
    insist(type(cfg['header_row']) is int and cfg['header_row'] > 0, 'Invalid header_row')
    required(cfg, ['batch', 'raw_sheet'])
    questions = index(cfg['questions'], 'id')
    insist(questions, 'No questions configured')
    for q in questions.values():
        insist(q['module'] in MODULES, 'Unknown question module')
        others = q.get('also_modules', [])
        insist(isinstance(others, list) and all(v in MODULES for v in others), 'Unknown also_modules entry')
    return questions


def stream_source(source, cfg, require_literal_sheet=False):
    """Read the selected source sheet and retain actual Excel row/column addresses."""
    insist(source.suffix.lower() in ('.xlsx', '.xlsm'), 'Use an XLSX or XLSM input')
    questions = validate_mapping(cfg)
    wb = load_workbook(source, read_only=True, data_only=False, keep_links=False)
    try:
        ws = wb[cfg['raw_sheet']]
        h = cfg['header_row']
        if ws.max_column is None:
            header = next(ws.iter_rows(min_row=h, max_row=h), ())
            insist(any(c.value is not None for c in header), 'Missing header on the configured source row')
            ws.calculate_dimension(force=True)
        id_col = col(ws, h, cfg['id'])
        fields = []
        for q in questions.values():
            extra = q.get('context', {})
            insist(not set(extra) & (set(REQUIRED) | {'scope', 'workbook_sha256', 'mapping_sha256'}), 'Reserved context field')
            specs = dict(question_text=q['text'], comparison_group=q['group'], language=q.get('language', cfg.get('language')))
            specs.update(extra)
            source_cols = {k: col(ws, h, v['from']) for k, v in specs.items() if isinstance(v, dict)}
            fields.append((q['id'], col(ws, h, q['column']), specs, source_cols))
        rows, ids = [], {}
        for n, cells in enumerate(ws.iter_rows(), 1):
            if require_literal_sheet:
                insist(not any(c.data_type == 'f' for c in cells),
                       'A formula in the original data sheet requires --mode sidecar')
            if n <= h or not any(c.value is not None for c in cells):
                continue
            id_cell = cells[id_col-1]
            insist(id_cell.value is not None, f'Missing respondent ID on source row {n}')
            k = key_for(id_cell)
            insist(k not in ids, f'Duplicate respondent key {k}')
            ids[k] = n
            for qid, qcol, specs, source_cols in fields:
                ref = f'{cfg["batch"]}/{ws.title}!{get_column_letter(qcol)}{n}'
                def value(c):
                    return '' if c.value is None else textval(c)
                data = {a: value(cells[source_cols[a]-1]) if a in source_cols else v for a,v in specs.items()}
                rec = dict(response_id=ref, source_ref=ref, respondent_key=k, question_id=qid,
                           answer_text=value(cells[qcol-1]), **data)
                required(rec, REQUIRED, allow_empty=('answer_text',))
                rows.append(rec)
        insist(ids, 'Empty source roster')
        index(rows, 'response_id')
        return rows, ids
    finally:
        wb.close()


def extract(args, path):
    cfg = read(args.config)
    rows, _ = stream_source(args.source, cfg)
    source_digest, mapping_digest = digest(args.source), fingerprint(cfg)
    for record in rows:
        record.update(workbook_sha256=source_digest, mapping_sha256=mapping_digest)
    headers = list(REQUIRED) + sorted(set().union(*(r.keys() for r in rows)) - set(REQUIRED))
    with path.open('w', newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)


def evidence_by_module(marks, questions, records, current):
    evidence = defaultdict(lambda: defaultdict(list))
    unique = set()
    for mark in marks:
        required(mark, ('response_id', 'respondent_key', 'source_ref', 'reason'))
        rec = records[mark['response_id']]
        k = rec['respondent_key']
        insist(k in current and mark['respondent_key']==k and mark['source_ref']==rec['source_ref'],
               'Mark refers to another respondent, source cell or historical case')
        q = questions[rec['question_id']]
        module = mark.get('module') or q['module']
        insist(module in [q['module']] + q.get('also_modules', []), 'Marked question is not mapped to the specified module')
        if not rec['answer_text'].strip():
            insist(mark.get('blank_basis', '').strip() and rec.get('route_status') not in ('skipped','not_shown'),
                   'Marking a blank needs a documented mandatory-path basis; a legal skip is not a missing answer')
        peer = mark.get('peer_response_id')
        comparison = ''
        if peer:
            other = records[peer]
            insist(peer!=rec['response_id'], 'A comparison cell must be distinct')
            comparison = f"对照 {other['respondent_key']} {other['source_ref']} {other['answer_text']}"
        key = (k, module, rec['response_id'], mark['reason'], peer)
        insist(key not in unique, 'Duplicate mark')
        unique.add(key)
        evidence[module][k].append((mark['reason'], rec['source_ref'], rec['answer_text'],
                                    comparison, mark.get('blank_basis', '')))
    return evidence


def export(args, path):
    cfg, prepared, frozen = (read(p) for p in (args.config, args.prepared, args.frozen))
    questions = validate_mapping(cfg)
    frozen_digest = frozen.pop('snapshot_sha256')
    insist(fingerprint(frozen)==frozen_digest and frozen['prepared_sha256']==digest(args.prepared),
           'Frozen review or prepared file changed')
    records, ids = stream_source(args.source, cfg, require_literal_sheet=args.mode=='full')
    source_digest, mapping_digest = digest(args.source), fingerprint(cfg)
    prior = index(prepared['records'], 'response_id')
    insist(len(records)==len(prior), 'Answer roster changed')
    for rec in records:
        old = prior[rec['response_id']]
        insist(old.get('workbook_sha256')==source_digest and old.get('mapping_sha256')==mapping_digest and
               all(old.get(field)==value for field, value in rec.items()), 'Source, mapping or original answer differs at '+rec['source_ref'])
    scope = prepared['case_scope']
    current = index(frozen['decisions'], 'case_id')
    insist(scope.keys()==ids.keys() and all(v in ('new','changed','history') for v in scope.values()), 'Prepared/source rosters differ')
    insist(set(current)=={i for i,s in scope.items() if s in ('new','changed')}, 'Current decision set differs')
    decisions = {}
    for k, d in current.items():
        required(d, ('case_id','decision','reason','evidence'))
        insist(d['decision'] in ('exclude','retain','review','not_assessable'), 'Unsupported case decision')
        if d['decision']=='exclude':
            status = '本期新增' if scope[k]=='new' else '本期变更复核'
            decisions[k] = (status, d.get('event',''), cfg['batch'], d['reason'], d['evidence'])
    if args.history:
        historical = index(table(args.history,'cases'), 'case_id')
        for k, d in historical.items():
            required(d, ('case_id','decision','reason','evidence','source_batch'))
            insist(d['decision'] in ('exclude','retain','transfer'), 'Invalid historical decision')
            insist(scope.get(k)!='new', 'A case labelled new is also in the historical ledger')
            if scope.get(k)=='history' and d['decision']=='exclude':
                decisions[k] = ('历史废卷返场','', d['source_batch'], d['reason'], d['evidence'])
    marks = evidence_by_module(table(args.marks,'marks'), questions, prior, current)
    wb = Workbook(write_only=True)
    if args.mode=='full':
        raw_ws = wb.create_sheet('原始数据')
        source_wb = load_workbook(args.source, read_only=True, data_only=False, keep_links=False)
        try:
            for row in source_wb[cfg['raw_sheet']]:
                output = []
                for c in row:
                    insist(c.data_type != 'f', 'A formula in the original data sheet requires --mode sidecar')
                    v = literal(raw_ws,c.value)
                    if c.value is not None:
                        v.data_type = c.data_type if c.data_type not in ('inlineStr','s') else 's'
                        v.number_format = c.number_format
                    output.append(v)
                raw_ws.append(output)
        finally:
            source_wb.close()
    else:
        ws = delivery_sheet(wb, '原始数据索引', [('序号',18),('源文件',32),('源工作表',24),('原行',12),('文件 SHA-256',70)])
        for k,n in ids.items():
            append_row(ws, [k,args.source.name,cfg['raw_sheet'],n,source_digest])

    for module, title in MODULES.items():
        ws = delivery_sheet(wb,title,[('序号',15),('范围',18),('本模块短原因',40),('原格',35),
                                      ('原答',50),('对照原格及原答',58),('空答展示依据',34)])
        n = 1
        for k, details in marks[module].items():
            if k not in decisions or k not in current:
                continue
            columns = list(details[0])
            if len(details) > 1:
                columns = []
                for field in zip(*details):
                    lines = [f'[{i}] {value}' for i, value in enumerate(field, 1)]
                    columns.append('\n'.join(lines) if any(field) else '')
            append_row(ws,[k,decisions[k][0]]+columns)
            n += 1
        ws.auto_filter.ref = f'A1:G{n}'
    time = delivery_sheet(wb,TIMING,[('序号',16),('质量审查批次',26),('范围',18),('变更说明',34),('裁决来源批次',26)])
    summary = delivery_sheet(wb,FINAL,[('序号',16),('范围',18),('整卷处置',14),('短原因',46),('裁决依据',52),('本期问题模块',45)])
    for k,(status,event,origin,reason,ref) in decisions.items():
        titles = [name for module,name in MODULES.items() if k in marks[module]]
        append_row(time,[k, cfg['batch'], status,event,origin])
        append_row(summary,[k,status,'剔除',reason,ref,'、'.join(titles)])
    time.auto_filter.ref = f'A1:E{1+len(decisions)}'
    summary.auto_filter.ref = f'A1:F{1+len(decisions)}'
    wb.save(path)
    insist(digest(args.source)==source_digest, 'Source file changed during export')
    actual = load_workbook(path, read_only=True)
    try:
        if args.mode == 'full':
            def populated_cells(sheet):
                for cells in sheet:
                    for cell in cells:
                        if cell.value is not None:
                            dtype = 's' if cell.data_type in ('inlineStr', 's') else cell.data_type
                            yield cell.coordinate, dtype, cell.value, cell.number_format
            original = load_workbook(args.source, read_only=True, data_only=False, keep_links=False)
            try:
                pairs = zip_longest(populated_cells(original[cfg['raw_sheet']]), populated_cells(actual['原始数据']))
                insist(all(a == b for a,b in pairs), 'Raw coordinates, values, types or number formats changed')
            finally:
                original.close()
        else:
            index_rows = actual['原始数据索引'].iter_rows(min_row=2, values_only=True)
            expected_index = ((k,args.source.name,cfg['raw_sheet'],n,source_digest) for k,n in ids.items())
            insist(all(a == b for a,b in zip_longest(index_rows, expected_index)), 'Source index mismatch')
        for module, title in MODULES.items():
            expected = set(marks[module]) & decisions.keys() & current.keys()
            out_ids = [r[0] for r in actual[title].iter_rows(min_row=2,values_only=True)]
            insist(len(out_ids)==len(expected) and set(out_ids)==expected, 'Exported module list differs')
        for title in (TIMING,FINAL):
            insist([r[0] for r in actual[title].iter_rows(min_row=2,values_only=True)]==list(decisions), 'Summary IDs differ')
    finally:
        actual.close()
    print('Current:',dict(Counter(d['decision'] for d in current.values())), 'Excluded by scope:',
          dict(Counter(values[0] for values in decisions.values())), 'Unique removals:',len(decisions))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    get = commands.add_parser('extract')
    report = commands.add_parser('export')
    for cmd in (get,report):
        cmd.add_argument('source',type=Path)
        cmd.add_argument('config',type=Path)
    for name in ('prepared','frozen','marks'):
        report.add_argument(name,type=Path)
    report.add_argument('--history',type=Path,help='Previously confirmed case outcomes')
    report.add_argument('--mode',choices=('full','sidecar'),default='full')
    for cmd in (get,report):
        cmd.add_argument('output',type=Path)
    args = parser.parse_args()
    try:
        expected = '.csv' if args.command=='extract' else '.xlsx'
        insist(args.output.suffix.lower()==expected and not args.output.exists(), 'Choose a new output with extension '+expected)
        with TemporaryDirectory(dir=args.output.parent) as td:
            temp = Path(td)/('output'+expected)
            (extract if args.command=='extract' else export)(args,temp)
            os.link(temp,args.output)
    except (ValueError, KeyError, OSError, TypeError, csv.Error) as e:
        parser.exit(2,f'{args.command}: {e}\n')

if __name__=='__main__':
    main()

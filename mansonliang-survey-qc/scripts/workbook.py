"""Extract text from .xlsx or annotate a plain three-sheet copy with frozen QC decisions."""
import argparse
import csv
import json
import os
import sys
import tempfile
from collections import defaultdict
from copy import copy
from pathlib import Path
from zipfile import ZipFile

from survey_qc import REQUIRED, digest, fingerprint, index, read, table

try:
    from openpyxl import load_workbook
    from openpyxl.styles import PatternFill
    from openpyxl.utils import column_index_from_string
except ImportError:
    sys.exit('Install openpyxl 3.1 or newer to use workbook.py')


def insist(ok, message):
    if not ok:
        raise ValueError(message)


def col(ws, row, selector):
    """A header name (string) or {"letter": "C", "header": "expected label"}."""
    if isinstance(selector, dict):
        num = column_index_from_string(selector['letter'])
        insist(1 <= num <= ws.max_column and ws.cell(row, num).value == selector['header'],
               f'{ws.title}: column {selector} differs from the specified header')
        return num
    hits = [c.column for c in ws[row] if c.value == selector]
    insist(isinstance(selector, str) and selector and len(hits) == 1,
           f'{ws.title}: missing or ambiguous header {selector!r}')
    return hits[0]


def key_for(cell):
    v = cell.value
    if isinstance(v, str) and cell.data_type not in ('f', 'e'):
        insist(bool(v.strip()) and v == v.strip(), f'Empty or padded ID at {cell.coordinate}')
        return v
    if type(v) is int and v >= 0:
        fmt = cell.number_format
        if fmt == 'General':
            return str(v)
        if fmt and not fmt.strip('0'):
            return str(v).zfill(len(fmt))
    raise ValueError(f'Use a text ID or a nonnegative integer with General/zero-padding at {cell.coordinate}')


def rowmap(ws, header, idcol):
    result = {}
    for cells in ws.iter_rows(min_row=header + 1):
        c = cells[idcol - 1]
        if c.value is None and not any(x.value is not None for x in cells):
            continue
        key = key_for(c)
        insist(key not in result, f'Duplicate ID {key!r} in {ws.title}')
        result[key] = c.row
    insist(result, f'Empty roster in {ws.title}')
    return result


def textval(cell):
    insist(cell.data_type not in ('f', 'e'), f'Expected a literal value at {cell.parent.title}!{cell.coordinate}')
    return '' if cell.value is None else str(cell.value)


def rows_from(ws, cfg):
    h = cfg['header_row']
    insist(type(h) is int and 1 <= h <= ws.max_row, 'Invalid raw header row')
    ids = rowmap(ws, h, col(ws, h, cfg['id']))
    questions = cfg['questions']
    qids = [q['id'] for q in questions]
    insist(qids and all(isinstance(v, str) and v and v.strip() == v for v in qids)
           and len(qids) == len(set(qids)), 'Need distinct question IDs')
    batch = cfg['batch']
    insist(isinstance(batch, str) and batch.strip(), 'Missing batch label')
    result = []
    for question in questions:
        qid = question['id']
        qcol = col(ws, h, question['column'])
        fields = dict(question_text=question['text'], comparison_group=question['group'],
                      language=question.get('language', cfg.get('language')))
        context = question.get('context', {})
        insist(not (set(context) & (set(REQUIRED) | {'scope','workbook_sha256','mapping_sha256'})), 'Reserved context field name')
        fields.update(context)
        selectors = {k: col(ws,h,v['from']) for k,v in fields.items() if isinstance(v,dict)}
        for key, r in ids.items():
            c = ws.cell(r,qcol)
            ref = f'{batch}/{ws.title}!{c.coordinate}'
            texts = {k: textval(ws.cell(r,selectors[k])) if k in selectors else v for k,v in fields.items()}
            insist(all(isinstance(texts[k],str) and texts[k].strip() for k in ('question_text','comparison_group','language')),
                   f'Missing question, comparison group or language at {ref}')
            result.append(dict(response_id=ref, respondent_key=key, question_id=qid,
                               answer_text=textval(c), source_ref=ref, **texts))
    index(result,'response_id')
    return result, ids


def checked_book(source, cfg):
    insist(source.suffix.lower()=='.xlsx', 'Provide an .xlsx file')
    wb=load_workbook(source, data_only=False)
    name=cfg['raw_sheet']
    insist(name in wb.sheetnames, 'Missing raw sheet '+name)
    return wb, wb[name]


def extract(args, target):
    cfg=read(args.config)
    wb, ws=checked_book(args.source,cfg)
    records,_=rows_from(ws,cfg)
    source_hash=digest(args.source)
    for r in records:
        r['workbook_sha256']=source_hash
        r['mapping_sha256']=fingerprint(cfg)
    fields=list(REQUIRED)+sorted(set().union(*(row.keys() for row in records)) - set(REQUIRED))
    with target.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)
    wb.close()


def plain_source(source, wb):
    with ZipFile(source) as z:
        special=('xl/drawings/','xl/tables/','xl/pivot','xl/externalLinks/','xl/activeX/',
                 'xl/ctrlProps/','xl/embeddings/','xl/charts/','xl/media/','xl/slicer','customXml/',
                 '_xmlsignatures/','xl/connections','xl/queryTables/','xl/comments','xl/threadedComments/')
        insist(not any(n.startswith(special) for n in z.namelist()),'Use a value-only working template for annotation')
    for sh in wb:
        insist(not sh.protection.sheet and not sh.merged_cells.ranges, 'Use an unprotected, unmerged value-only template')
        for row in sh:
            for c in row:
                insist(c.data_type != 'f', f'Formula at {sh.title}!{c.coordinate}; use value-only working template')


def named_columns(ws, h, cfg):
    cols={k:col(ws,h,v) for k,v in cfg.items()}
    insist(len(set(cols.values()))==len(cols), f'Output column overlap in {ws.title}')
    return cols


def put(c, value):
    insist(c.value is None, f'Output destination already occupied: {c.parent.title}!{c.coordinate}')
    insist(isinstance(value,str) and len(value)<=32767, f'Invalid or overlong text at {c.coordinate}')
    c.value=value
    c.data_type='s'   # Researcher and respondent text can start with an equals sign.


def apply(args, target):
    cfg=read(args.config)
    wb,raw=checked_book(args.source,cfg)
    proc_cfg=cfg['process']
    sum_cfg=cfg['summary']
    insist(len(wb.sheetnames)==3 and set(wb.sheetnames)=={raw.title,proc_cfg['sheet'],sum_cfg['sheet']},
           'Apply requires exactly the configured raw, process and summary sheets')
    plain_source(args.source,wb)
    proc=wb[proc_cfg['sheet']]
    summary=wb[sum_cfg['sheet']]
    prepared=read(args.prepared)
    snapshot=read(args.frozen)
    expected=snapshot.pop('snapshot_sha256')
    insist(fingerprint(snapshot)==expected and snapshot['prepared_sha256']==digest(args.prepared),
           'Frozen snapshot does not match the prepared file')
    records,raw_ids=rows_from(raw,cfg)
    prior=index(prepared['records'],'response_id')
    insist(set(prior)=={r['response_id'] for r in records}, 'Answer set changed since extraction')
    source_hash=digest(args.source)
    mapping_hash=fingerprint(cfg)
    for r in records:
        old=prior[r['response_id']]
        insist(old.get('workbook_sha256')==source_hash and old.get('mapping_sha256')==mapping_hash and all(old.get(k)==v for k,v in r.items()),
               'Workbook, mapping or extracted answer changed at '+r['source_ref'])
    ph=proc_cfg['header_row']
    sh=sum_cfg['header_row']
    proc_ids=rowmap(proc,ph,col(proc,ph,proc_cfg['id']))
    insist(proc_ids.keys()==raw_ids.keys()==prepared['case_scope'].keys(),'Raw, process and prepared case IDs differ')
    current=index(snapshot['decisions'],'case_id')
    insist(set(current)=={k for k,v in prepared['case_scope'].items() if v in ('new','changed')}, 'Frozen case coverage differs')
    modules={q['module'] for q in cfg['questions']}
    insist(all(isinstance(m,str) and m.strip() for m in modules), 'Invalid module')
    insist(modules==set(proc_cfg['modules'])==set(sum_cfg['modules']), 'Module columns do not match questions')
    q_by_id={q['id']:q for q in cfg['questions']}
    addresses={k:col(proc,ph,v.get('process_column',v['column'])) for k,v in q_by_id.items()}
    pc=named_columns(proc,ph,dict(proc_cfg['modules'],__id=proc_cfg['id'],__decision=proc_cfg['decision']))
    sc=named_columns(summary,sh,dict(sum_cfg['modules'],__id=sum_cfg['id'],__decision=sum_cfg['decision'],__reason=sum_cfg['reason']))
    insist(not modules.intersection({'__id','__decision','__reason'}),'Reserved module name')
    insist(not (set(addresses.values()) & set(pc.values())) and len(set(addresses.values()))==len(addresses),
           'Process answer columns overlap each other or an output column')
    insist(all(c.value is None for row in summary.iter_rows(min_row=sh+1) for c in row), 'Summary must be blank below headers')
    for r in records:
        k=r['respondent_key']; c=proc.cell(proc_ids[k],addresses[r['question_id']])
        insist(textval(c)==r['answer_text'],f'Process answer differs at {proc.title}!{c.coordinate}')
    for k,row_num in proc_ids.items():
        for dest in list(modules)+['__decision']:
            insist(proc.cell(row_num,pc[dest]).value is None, 'Use a clean template; output fields must be blank')
    marks=table(args.marks,'marks')
    notes=defaultdict(lambda: defaultdict(list))
    peach=PatternFill('solid',fgColor='FFFCE4D6')
    for mark in marks:
        rid=mark['response_id']
        insist(rid in prior, 'Unknown marked response '+rid)
        rec=prior[rid];k=rec['respondent_key'];mod=q_by_id[rec['question_id']]['module']
        insist(k in current and mark['respondent_key']==k and mark['source_ref']==rec['source_ref'],
               'Mark is outside current scope or references the wrong respondent/cell')
        why=mark['reason'].strip()
        insist(why,'Empty mark reason')
        c=proc.cell(proc_ids[k],addresses[rec['question_id']])
        c.fill=peach; font=copy(c.font);font.color='FFFF0000';c.font=font
        if why not in notes[k][mod]:
            notes[k][mod].append(why)
    destrow=sh
    flags={'exclude':'Y','retain':'','review':'待核','not_assessable':'未评估'}
    for k,dec in current.items():
        flag=flags[dec['decision']]
        if flag:put(proc.cell(proc_ids[k],pc['__decision']),flag)
        for mod,why in notes[k].items():
            put(proc.cell(proc_ids[k],pc[mod]),'；'.join(why))
        if flag!='Y':continue
        destrow+=1
        for field,value in (('__id',k),('__reason',dec['reason']),('__decision','Y')):
            put(summary.cell(destrow,sc[field]),value)
        for mod,why in notes[k].items():
            put(summary.cell(destrow,sc[mod]),'；'.join(why))
    for k in current:
        if notes.get(k) or current[k]['decision']=='exclude':
            idcell=proc.cell(proc_ids[k],pc['__id'])
            font=copy(idcell.font);font.color='FFFF0000';idcell.font=font
    wb.save(target)
    saved=load_workbook(target)
    saved_raw=saved[raw.title]
    def values(sh):
        for row in sh:
            for cell in row:
                if cell.value is not None:
                    yield (cell.coordinate, cell.data_type, cell.value, cell.number_format)
    from itertools import zip_longest
    insist(all(a==b for a,b in zip_longest(values(raw),values(saved_raw))),
           'Raw values, coordinates, types or numeric format changed in saved copy')
    saved_process=saved[proc.title]; saved_summary=saved[summary.title]
    excluded={k for k,dec in current.items() if dec['decision']=='exclude'}
    actual=[saved_summary.cell(r,sc['__id']).value for r in range(sh+1,destrow+1)]
    insist(len(actual)==len(excluded) and set(actual)==excluded,'Saved summary IDs differ')
    for mark in marks:
        r=prior[mark['response_id']]
        c=saved_process.cell(proc_ids[r['respondent_key']],addresses[r['question_id']])
        insist(c.fill.fgColor.rgb=='FFFCE4D6' and c.font.color.rgb=='FFFF0000',
               f'Saved color missing at {c.coordinate}')
    saved.close();wb.close()
    return len(current),destrow-sh,len(marks)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='command',required=True)
    e=sub.add_parser('extract')
    a=sub.add_parser('apply')
    for parser in (e,a):
        parser.add_argument('source',type=Path);parser.add_argument('config',type=Path)
    a.add_argument('prepared',type=Path);a.add_argument('frozen',type=Path);a.add_argument('marks',type=Path)
    for parser in (e,a):
        parser.add_argument('output',type=Path)
    args=p.parse_args()
    try:
        ext='.csv' if args.command=='extract' else '.xlsx'
        insist(args.output.suffix.lower()==ext,'Expected output extension '+ext)
        insist(not args.output.exists(), 'Output exists; choose another filename')
        with tempfile.TemporaryDirectory(dir=args.output.parent) as d:
            target=Path(d)/('result'+ext)
            if args.command=='extract':
                extract(args,target)
            else:
                n,total,marked=apply(args,target)
            os.link(target,args.output)  # Same-volume publication; existing output is never replaced.
        if args.command=='apply':
            print(f'{n} decisions, {total} unique exclusions, {marked} mark entries')
    except (ValueError,KeyError,OSError,csv.Error,TypeError) as ex:
        p.exit(2,f'{args.command}: {ex}\n')

if __name__=='__main__':
    main()

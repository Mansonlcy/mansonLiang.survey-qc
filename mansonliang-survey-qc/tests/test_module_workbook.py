"""Synthetic full workflow, source integrity, scopes, formula handling and isolation."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

try:
    from openpyxl import Workbook, load_workbook
except ImportError:
    Workbook = None

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipIf(Workbook is None, 'Excel extras require openpyxl')
class ModuleWorkbookTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.mapping = json.loads((ROOT/'assets/module-mapping.json').read_text())
        self.json('mapping.json', self.mapping)
        self.input()

    def input(self, formula=False):
        wb = Workbook()
        raw = wb.active
        raw.title = self.mapping['raw_sheet']
        raw.append(['样本键','首提','推荐理由','工作用法','工作题展示','附加值'])
        raw.append([1,'=memo','明确无使用','本次确实用了','asked',10])
        raw['A2'].number_format='000'
        raw['B2'].data_type='s'
        raw.append(['002','某品牌','我会推荐',None,'skipped',0])
        raw.append(['H1','品牌丙',None,'历史任务','asked',1])
        raw.append(['U3','品牌甲','便宜','后续补完的原文','asked',2])
        raw.append(['FIX','品牌乙','短答',None,'asked',3])
        raw.append(['PEND','其他',None,None,'asked',4])
        if formula:
            raw['F2']='=1+2'
        wb.create_sheet('其他页')['A1']='=5+5'
        wb.save(self.dir/'source.xlsx')

    def run_cmd(self, script, *args, ok=True):
        result = subprocess.run([sys.executable,'-B',str(ROOT/'scripts'/script),*args],
                                cwd=self.dir,text=True,capture_output=True,check=False)
        self.assertEqual(result.returncode==0,ok,result.stdout+result.stderr)
        return result

    def json(self, name, value):
        (self.dir/name).write_text(json.dumps(value,ensure_ascii=False),encoding='utf8')

    def prepare(self):
        self.run_cmd('module_workbook.py','extract','source.xlsx','mapping.json','answers.csv')
        self.json('roster.json',[{'case_id':i,'scope':s} for i,s in
                                [('001','new'),('002','new'),('H1','history'),('U3','changed'),('FIX','changed'),('PEND','new')]])
        self.run_cmd('survey_qc.py','prepare','answers.csv','prep.json','--roster','roster.json')
        self.json('decisions.json',[dict(case_id=i,decision=d,reason='人工短原因'+i,evidence='本项目审查记录'+i,
                                        event='补访完成' if i=='FIX' else '') for i,d in
                                   [('001','exclude'),('002','retain'),('U3','exclude'),('FIX','retain'),('PEND','review')]])
        self.run_cmd('survey_qc.py','freeze','prep.json','decisions.json','frozen.json','--version','demo')
        self.json('history.json',[
            dict(case_id=i,decision='exclude',reason='已确认历史原因',evidence='历史反馈',source_batch='wave-a')
            for i in ['H1','FIX','已缺席']])
        def mark(r,c,k,reason,**extra):
            ref='wave-b/调查原答!'+c+str(r)
            return dict(response_id=ref,source_ref=ref,respondent_key=k,reason=reason,**extra)
        self.marks=[mark(2,'B','001','首提不对应品牌'),mark(2,'D','001','同一任务的陈述前后矛盾',
                    module='comparison',peer_response_id='wave-b/调查原答!C2'),
                    mark(3,'B','002','只影响首提'),mark(5,'D','U3','访谈问题')]
        self.json('marks.json',self.marks)

    def export(self, *extra, ok=True):
        return self.run_cmd('module_workbook.py','export','source.xlsx','mapping.json','prep.json',
                            'frozen.json','marks.json','result.xlsx','--history','history.json',*extra,ok=ok)

    def test_real_entrypoints_full_export(self):
        self.prepare()
        sha=hashlib.sha256((self.dir/'source.xlsx').read_bytes()).hexdigest()
        self.export()
        wb=load_workbook(self.dir/'result.xlsx')
        self.assertEqual(wb.sheetnames,['原始数据','品牌无提示','问卷开放题','访谈开放题','访谈与问卷对照','QC时间','RE反馈'])
        self.assertEqual(wb.worksheets[0]['A2'].value,1)
        self.assertEqual(wb.worksheets[0]['A2'].number_format,'000')
        self.assertEqual(wb.worksheets[0]['B2'].data_type,'s')
        self.assertEqual(wb.worksheets[0]['B2'].value,'=memo')
        self.assertEqual(wb.worksheets[1]['E2'].value,'=memo')
        self.assertEqual(wb.worksheets[1]['E2'].data_type,'s')
        for n,expected in enumerate([['001'],[],['U3'],['001'],['001','U3','H1'],['001','U3','H1']],1):
            self.assertEqual([r[0] for r in wb.worksheets[n].iter_rows(min_row=2,values_only=True)],expected)
        self.assertEqual(wb['RE反馈']['B4'].value,'历史废卷返场')
        self.assertEqual(wb['RE反馈']['F2'].value,'品牌无提示、访谈与问卷对照')
        self.assertIn('wave-b/调查原答!C2',wb['访谈与问卷对照']['F2'].value)
        wb.close()
        self.assertEqual(hashlib.sha256((self.dir/'source.xlsx').read_bytes()).hexdigest(),sha)
        self.export(ok=False)

    def test_formula_sidecar(self):
        self.input(formula=True)
        self.prepare()
        self.export(ok=False)
        self.assertFalse((self.dir/'result.xlsx').exists())
        self.export('--mode','sidecar')
        wb=load_workbook(self.dir/'result.xlsx')
        self.assertEqual(wb.sheetnames[0],'原始数据索引')
        self.assertEqual(wb.worksheets[0]['A2'].value,'001')
        self.assertEqual(wb.worksheets[0]['D2'].value,2)
        self.assertEqual(wb.worksheets[0]['E2'].value,hashlib.sha256((self.dir/'source.xlsx').read_bytes()).hexdigest())
        wb.close()

    def test_module_pairs_multiple_marks_with_their_own_quotes_and_peers(self):
        wb = load_workbook(self.dir/'source.xlsx')
        raw = wb[self.mapping['raw_sheet']]
        raw['C2'] = raw['D2'] = '同一段回答'
        wb.save(self.dir/'source.xlsx')
        wb.close()
        self.prepare()
        refs = ['wave-b/调查原答!C2', 'wave-b/调查原答!D2']
        marks = [dict(response_id=ref, source_ref=ref, respondent_key='001',
                      reason='两问复用相同解释', module='comparison') for ref in refs]
        marks[1]['peer_response_id'] = 'wave-b/调查原答!B2'
        self.json('marks.json', marks)
        self.export()
        wb = load_workbook(self.dir/'result.xlsx', read_only=True)
        try:
            row, = wb['访谈与问卷对照'].iter_rows(min_row=2, values_only=True)
            self.assertEqual(row[:5], ('001','本期新增','[1] 两问复用相同解释\n[2] 两问复用相同解释',
                                       f'[1] {refs[0]}\n[2] {refs[1]}','[1] 同一段回答\n[2] 同一段回答'))
            self.assertEqual(row[5], '[1] \n[2] 对照 001 wave-b/调查原答!B2 =memo')
            self.assertIsNone(row[6])
        finally:
            wb.close()

    def test_rejects_stale_input_or_wrong_source(self):
        self.prepare()
        for field,value in [('respondent_key','002'),('source_ref','wave-b/调查原答!B3'),('module','survey')]:
            marks=[dict(self.marks[0],**{field:value})]
            self.json('marks.json',marks); self.export(ok=False)
        self.json('marks.json',[dict(self.marks[0],response_id='wave-b/调查原答!D3',
                  source_ref='wave-b/调查原答!D3',respondent_key='002',blank_basis='已核实')])
        self.export(ok=False)
        self.json('marks.json',self.marks)
        orig=(self.dir/'mapping.json').read_bytes()
        self.json('mapping.json',dict(self.mapping,language='other'));self.export(ok=False)
        (self.dir/'mapping.json').write_bytes(orig)
        frozen=json.loads((self.dir/'frozen.json').read_text());frozen['decisions'][0]['decision']='retain'
        self.json('frozen.json',frozen);self.export(ok=False)
        self.assertFalse((self.dir/'result.xlsx').exists())

    def test_duplicate_ids(self):
        wb=load_workbook(self.dir/'source.xlsx')
        wb.worksheets[0]['A3']='001';wb.save(self.dir/'source.xlsx');wb.close()
        self.run_cmd('module_workbook.py','extract','source.xlsx','mapping.json','answers.csv',ok=False)
        self.assertFalse((self.dir/'answers.csv').exists())

    def test_streaming_source_without_dimensions(self):
        wb = Workbook(write_only=True)
        sheet = wb.create_sheet(self.mapping['raw_sheet'])
        sheet.append(['样本键', '首提', '推荐理由', '工作用法', '工作题展示'])
        sheet.append(['001', '合成品牌'])
        sheet.append(['002', '另一品牌', '好用', '手动编辑', 'asked'])
        wb.save(self.dir/'source.xlsx')
        self.mapping['id'] = {'letter':'A', 'header':'样本键'}
        self.json('mapping.json', self.mapping)
        self.run_cmd('module_workbook.py','extract','source.xlsx','mapping.json','answers.csv')
        self.run_cmd('survey_qc.py','prepare','answers.csv','prep.json')
        data = json.loads((self.dir/'prep.json').read_text())
        work = next(r for r in data['records'] if r['response_id']=='wave-b/调查原答!D2')
        self.assertEqual((work['answer_text'], work['route_status']), ('', ''))
        self.json('decisions.json', [dict(case_id=k, decision='retain', reason='已核实', evidence='样本证据')
                                     for k in ('001','002')])
        self.run_cmd('survey_qc.py','freeze','prep.json','decisions.json','frozen.json','--version','sample')
        self.json('marks.json', [])
        self.run_cmd('module_workbook.py','export','source.xlsx','mapping.json','prep.json','frozen.json',
                     'marks.json','result.xlsx')
        out = load_workbook(self.dir/'result.xlsx', read_only=True)
        try:
            self.assertIsNone(out['原始数据']['D2'].value)
            self.assertEqual(out['原始数据']['E3'].value, 'asked')
        finally:
            out.close()

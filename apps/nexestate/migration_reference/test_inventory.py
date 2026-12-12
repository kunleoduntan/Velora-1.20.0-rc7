import unittest, tempfile, pathlib, json, os
from build_inventory import build
class MigrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(); cls.root=pathlib.Path(cls.temp.name); cls.r=build(os.environ.get('NEXESTATE_SOURCE','/mnt/data/nexestate.zip'),cls.root)
    @classmethod
    def tearDownClass(cls): cls.temp.cleanup()
    def test_counts(self): self.assertEqual((self.r['doctypes'],self.r['parent'],self.r['children']),(111,94,17))
    def test_child_references(self): self.assertEqual(self.r['metadata_issues'],[])
    def test_company_context(self):
        self.assertEqual(self.r['removed_company_fields'],[['Estate','company']]); d=json.loads((self.root/'metadata_candidates/estate/metadata.json').read_text()); self.assertNotIn('company',[f['fieldname'] for f in d['fields']]); self.assertNotIn('engine',d)
    def test_all_candidates(self): self.assertEqual(len(list(self.root.glob('metadata_candidates/*/metadata.json'))),111)
    def test_schedule_inventory(self): self.assertEqual(sum(map(len,self.r['schedules'].values())),14)
    def test_links(self): self.assertEqual(sum(x['kind']=='Link' for x in self.r['references']),208)
if __name__=='__main__': unittest.main()

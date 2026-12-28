import sys,unittest,random
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"install"))
from layout import *
def table(disk="/dev/nvme0n1",sector=512):
    u=GIB//sector
    return {"device":disk,"unit":"sectors","label":"gpt","firstlba":34,"lastlba":128*u-34,"sectorsize":sector,
            "partitions":[{"node":node(disk,i+1),"type":typ,"start":a,"size":b-a,"uuid":str(i)}
            for i,(typ,a,b) in enumerate([(ESP_TYPE,MIB//sector,u//4),("Windows",u//4,60*u),("Recovery",125*u,127*u)])]}
class Planner(unittest.TestCase):
    def setUp(self):
        self.d="/dev/nvme0n1";self.esp=self.d+"p1";self.t=table();self.g=gaps(128*GIB,512,self.t)[0]
    def make(self,**params):
        args=dict(disk=self.d,size=128*GIB,unit=512,table=self.t,mode="alongside",uefi=True,extent=self.g,amount=32*GIB,esp=self.esp)
        args.update(params)
        return plan(**args)
    def test_existing_esp(self):
        p=self.make()
        self.assertEqual(p.root,self.d+"p4")
        self.assertEqual(p.additions,(Partition(4,"Linux",self.g.allocate(32*GIB)[0]),))
        self.assertFalse(p.fresh_esp)
        self.assertEqual(p.confirmation,"INSTALL "+self.d)
    def test_geometry(self):
        for size in (512,4096):
            t=table(sector=size)
            gap=gaps(128*GIB,size,t)[0]
            p=self.make(unit=size,table=t,extent=gap,esp="")
            self.assertEqual([x.role for x in p.additions],["EFI","Linux"])
            self.assertEqual(p.additions[0].space.start*size,60*GIB)
            self.assertEqual(p.additions[1].space.start*size,60*GIB+512*MIB)
            self.assertTrue(p.fresh_esp)
    def test_blank(self):
        t=self.make(mode="alongside",uefi=False,table=None,pristine=True,extent=gaps(128*GIB,512,None)[0],esp="")
        self.assertEqual([x.role for x in t.additions],["BIOS","EFI","Linux"])
        self.assertFalse(t.additions[-1].space.stop*512>34*GIB)
    def test_invalid(self):
        for args in (dict(mode="strange"),dict(disk="/dev/loop0"),dict(uefi=False),dict(amount=0),dict(amount=-1),
           dict(amount=10*GIB),dict(amount=65*GIB+MIB),dict(esp=self.d+"p2"),dict(esp="/dev/sdb1"),
           dict(esp="",amount=65*GIB),dict(esp="",table=None),dict(extent=Extent(0,1000000000,512)),
           dict(table=dict(self.t,label="dos")),dict(mode="partition",existing=self.d+"p2"),dict(mode="partition",existing=self.esp)):
            with self.subTest(**args),self.assertRaises(Unsafe):self.make(**args)
    def test_manual(self):
        self.t["partitions"][1]["type"]=LINUX_TYPES[0]
        p=self.make(mode="partition",existing=self.d+"p2")
        self.assertEqual(p.confirmation,"FORMAT "+self.d+"p2")
        self.assertEqual(p.additions,())
        verify_after(p,self.t)
        self.t["partitions"][0]["size"]+=1
        with self.assertRaises(Unsafe):verify_after(p,self.t)
    def test_verify(self):
        p=self.make()
        with self.assertRaises(Unsafe):verify_after(p,self.t)
        a=p.additions[-1].space
        self.t["partitions"].append({"node":p.root,"start":a.start,"size":a.stop-a.start,"type":LINUX_TYPES[1]})
        verify_after(p,self.t)
        self.t["partitions"][0]["uuid"]="changed"
        with self.assertRaises(Unsafe):verify_after(p,self.t)
    def test_overlap(self):
        self.t["partitions"][1]["start"]-=1
        with self.assertRaises(Unsafe):self.make()
    def test_fuzz(self):
        rng=random.Random(920)
        for _ in range(1200):
            unit=rng.choice([512,4096]);t=table(sector=unit);u=GIB//unit
            points=sorted(rng.sample(range(1,127),rng.choice([2,4,8,16])))
            used=list(zip(points[::2],points[1::2]))
            t["partitions"]=[{"node":node(self.d,i+1),"start":a*u,"size":(b-a)*u,"type":"Windows"} for i,(a,b) in enumerate(used)]
            for g in gaps(128*GIB,unit,t):
                if g.size<21*GIB:continue
                p=self.make(table=t,unit=unit,extent=g,esp="",amount=20*GIB)
                for a,b in used:
                    self.assertTrue(all(n.space.stop<=a*u or n.space.start>=b*u for n in p.additions))
if __name__=="__main__":unittest.main()


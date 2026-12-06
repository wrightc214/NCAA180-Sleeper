"""Independent Python/JS scoring parity, metadata, and immutable export checks.
Run: python -m unittest discover -s tests -p 'test_scoreboard*.py'
"""
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, 'scripts')
from scoreboard_data import normalized, player_map, standard_settings


class ScoreboardTests(unittest.TestCase):
    def test_majority_and_explicit_standard(self):
        self.assertEqual(standard_settings({'a':{'x':1},'b':{'x':1,'zero':0},'c':{'x':2}},{'xp':0}),{'x':1,'xp':0})
        with self.assertRaises(ValueError):
            standard_settings({'a':{'x':1},'b':{'x':2}},{})

    def test_missing_and_multiple_positions_survive(self):
        p=player_map()
        self.assertIn('12015',p)
        self.assertIn('WR',p['12530']['positions'])
        self.assertIn('5086',p)

    def test_python_javascript_parity(self):
        # Independent sum: projection feeds already expose scoring categories;
        # test current and every saved game-time week against all league rules.
        scoring=json.loads(Path('data/projections/2026/scoring.json').read_text())
        cases=[]
        for file in sorted(Path('data/projections/2026/gametime').glob('*_proj.csv')):
            with file.open(newline='') as f:
                for r in csv.DictReader(f):
                    stats=json.loads(r['Stats'] or '{}')
                    for rules in scoring.values():
                        expected=round(sum(float(stats.get(k,0) or 0)*v for k,v in rules.items()),2)
                        cases.append([stats,rules,expected])
        script="const C=require('./reports/assets/scoreboard-core.js');let b='';process.stdin.on('data',x=>b+=x);process.stdin.on('end',()=>{const c=JSON.parse(b);const bad=c.filter(([s,r,v])=>Math.abs(C.score(s,r)-v)>.011);console.log(JSON.stringify({cases:c.length,bad:bad.length}));if(bad.length){console.log(JSON.stringify(bad.slice(0,1)));process.exit(1);}});"
        result=subprocess.run(['node','-e',script],input=json.dumps(cases),capture_output=True,text=True,check=False)
        self.assertEqual(result.returncode,0,result.stdout[:2000]);report=json.loads(result.stdout)
        self.assertGreater(report['cases'],50000)
        print('Independent Python/JS parity:',report)

    def test_exports_are_immutable_on_rebuild(self):
        files=list(Path('data/scoreboard/2026').glob('week-*.json'))
        before={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
        # The offline rebuild rewrites the live index/player map/page; snapshot everything it can touch and put it
        # back afterwards so running the tests never changes published data.
        touched=[p for p in Path('data/scoreboard').rglob('*') if p.is_file()]+[Path('reports/scoreboard.html')]
        saved={p:p.read_bytes() for p in touched if p.exists()}
        try:
            subprocess.run([sys.executable,'scripts/scoreboard_data.py','--offline'],check=True,capture_output=True)
            self.assertEqual(before,{p:hashlib.sha256(p.read_bytes()).hexdigest() for p in files})
        finally:
            for p in Path('data/scoreboard').rglob('*'):
                if p.is_file() and p not in saved:
                    p.unlink()
            for p,b in saved.items():
                p.write_bytes(b)


class PostseasonRecordTests(unittest.TestCase):
    """Task 5.48: postseason cards show one combined W-L (regular season + CCG + this season's postseason
    games before this week), the #200 playoff-card rule, in the data behind post.sides[].Rec."""
    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())
        self.st, self.ps = self.tmp / 'standings.csv', self.tmp / 'post.csv'
        self.st.write_text('Year,LeagueID,LeagueName,RosterID,Wins,Losses\n'
                           '2026,P12,NCAA PAC 12,8,10,1\n2026,P12,NCAA PAC 12,4,11,0\n2026,SB,NCAA SUN BELT,9,9,2\n2025,P12,NCAA PAC 12,8,1,10\n')
        cols = 'Year,Round,Week,GameID,LeagueID,RosterID,Team,Outcome,Status'
        self.ps.write_text(cols + '\n' + '\n'.join([
            '2026,CCG,12,C1,P12,8,Colorado,Loss,Final', '2026,CCG,12,C1,P12,4,Washington State,Win,Final',
            '2026,Playoff,13,PO1,SB,9,Southern Miss,Win,Final', '2026,Playoff,13,PO1,P12,8,Colorado,Loss,Final',
            '2026,Playoff,14,PO2,SB,9,Southern Miss,,Pending', '2025,CCG,12,X,P12,8,Colorado,Win,Final']) + '\n')

    def recs(self, wk):
        from scoreboard_data import post_records
        return post_records(2026, wk, standings=self.st, season=self.ps)

    def test_ccg_loser_shows_combined_record(self):
        r = self.recs(13)
        self.assertEqual(r[('P12', '8')], '10-2')   # Colorado: 10-1 + CCG loss
        self.assertEqual(r[('P12', '4')], '12-0')   # CCG winner
        self.assertEqual(r[('SB', '9')], '9-2')     # no CCG; its week 13 game is this week, not counted

    def test_week_13_result_counts_in_week_14_only(self):
        self.assertEqual(self.recs(14)[('SB', '9')], '10-2')
        self.assertEqual(self.recs(14)[('P12', '8')], '10-3')

    def test_applied_to_postseason_sides(self):
        from scoreboard_data import apply_post_records
        games = [{'sides': [{'LeagueID': 'SB', 'RosterID': '9', 'Rec': '9-2'}, {'LeagueID': 'P12', 'RosterID': '8', 'Rec': '10-1'}]}]
        self.assertEqual(apply_post_records(games, 2026, 13, standings=self.st, season=self.ps), 1)
        self.assertEqual([s['Rec'] for s in games[0]['sides']], ['9-2', '10-2'])

    def test_published_week_13_colorado(self):
        d = json.loads(Path('data/scoreboard/2026/week-13.json').read_text())
        col = [s for g in d['games'] for s in g['sides'] if s['Team'] == 'Colorado']
        self.assertEqual([s['Rec'] for s in col], ['10-2'])


if __name__=='__main__':unittest.main()

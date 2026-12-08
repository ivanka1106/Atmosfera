import json
from pathlib import Path
from django.core.management.base import BaseCommand
from django.utils.translation import override
from studio.policies import policy
from studio.assistant_engine import retrieve

class Command(BaseCommand):
    help='Internal topic/source coverage check, not an independent benchmark of answer quality.'
    def add_arguments(self,parser):parser.add_argument('--output',default='policy_sources_check.json')
    def handle(self,*args,**options):
        rows=[]
        for language in ('uk',):
            cases=[(r['slug'],r[language]['title']) for r in policy()['articles']]+[('prices','Ціни вартість' if language=='uk' else 'Class prices')]
            with override(language):
                for expected,question in cases:
                    sources=[a.slug for a in retrieve(question)]
                    rows.append({'language':language,'question':question,'expected_source':expected,'actual_sources':sources,'top1_correct':bool(sources and sources[0]==expected),'top3_correct':expected in sources})
        result={'policy_version':policy()['version'],'kind':'internal_topic_coverage','cases':len(rows),'top1_correct':sum(r['top1_correct'] for r in rows),'top3_correct':sum(r['top3_correct'] for r in rows),'limits':'Queries use article titles. This is source coverage, not independent retrieval accuracy, semantic answer quality, or proof of real model generation.','results':rows}
        Path(options['output']).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        self.stdout.write(f"Top1 {result['top1_correct']}/{result['cases']}; Top3 {result['top3_correct']}/{result['cases']}. No model generation was requested.")

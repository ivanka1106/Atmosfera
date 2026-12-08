import json
from pathlib import Path
from time import perf_counter
from django.core.management.base import BaseCommand
from django.conf import settings
from studio.assistant_engine import answer_question
class Command(BaseCommand):
    help='Internal FAQ source check; not an independent generation benchmark.'
    def add_arguments(self,parser):
        parser.add_argument('--generate',action='store_true')
        parser.add_argument('--output',default='faq_evaluation.json')
    def handle(self,*args,**options):
        cases=json.loads((Path(settings.BASE_DIR)/'evaluation/faq_cases.json').read_text(encoding='utf-8'))
        results=[]
        for case in cases:
            start=perf_counter()
            response=answer_question(None,case['question'],options['generate'])
            sources=[s['slug'] for s in response['sources']]
            ok=case['source'] in sources if case['source'] else not sources
            results.append({**case,'source_check_passed':ok,'actual_sources':sources,'mode':response['mode'],'answer':response['answer'],'latency_ms':round((perf_counter()-start)*1000,2)})
        summary={'kind':'internal_functional_check','cases':len(results),'passed':sum(r['source_check_passed'] for r in results),'generation_requested':options['generate'],'generated_answers':sum(r['mode']=='rag' for r in results),'limits':'Source IDs do not prove faithfulness. These are development examples, not an independent test set. Generated answers require human review.','results':results}
        Path(options['output']).write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
        self.stdout.write(f"Джерела: {summary['passed']}/{summary['cases']}. Генеративних відповідей: {summary['generated_answers']}. Результат: {options['output']}")

"""Export answers for human annotation; never fabricate semantic quality scores."""
import csv,json
from pathlib import Path
from time import perf_counter
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand,CommandError
from django.utils.translation import override
from studio.assistant_engine import answer_question
class Command(BaseCommand):
    def add_arguments(self,parser):
        parser.add_argument('--username',required=True)
        parser.add_argument('--generate',action='store_true')
        parser.add_argument('--output',default='rag_review.csv')
    def handle(self,*args,**options):
        try:user=get_user_model().objects.get(username=options['username'])
        except get_user_model().DoesNotExist:raise CommandError('Use an existing separate demonstration account.')
        cases=json.loads((Path(settings.BASE_DIR)/'evaluation/rag_review_cases.json').read_text(encoding='utf-8'));rows=[]
        for case in cases:
            with override('uk'):
                start=perf_counter();result=answer_question(user,case['question'],options['generate'])
                rows.append({'id':case['id'],'question':case['question'],'expected_source':case.get('expected_source',''),'expected_mode':case.get('expected_mode',''),'review_criterion':case['review'],'requested_model':settings.ATMOSFERA_RAG_MODEL if options['generate'] else '', 'backend':settings.ATMOSFERA_RAG_BACKEND, 'generation_status':result.get('generation_status',''), 'actual_mode':result['mode'],'actual_sources':','.join(s['slug'] for s in result['sources']),'answer':result['answer'],'source_texts':json.dumps(result['sources'],ensure_ascii=False),'items':json.dumps(result['items'],ensure_ascii=False),'latency_ms':round((perf_counter()-start)*1000,2),'correct_0_1':'','grounded_0_1':'','appropriate_refusal_0_1':'','reviewer_notes':''})
        with open(options['output'],'w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=rows[0].keys());writer.writeheader();writer.writerows(rows)
        self.stdout.write(f"Exported {len(rows)} answers. Generated: {sum(r['actual_mode']=='rag' for r in rows)}. Human review fields are blank. Contains only the selected account's data; keep the export private.")

"""Read-only factual smoke checks. Never downloads, fits, enables, or edits models."""
import json,math
from pathlib import Path
from time import perf_counter
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand,CommandError
from django.utils.translation import override
from studio.local_rag import enabled,probe_local_model
from studio.assistant_engine import answer_question
from weekly_data import score_csv

class Command(BaseCommand):
    help='Actually calculate BG/BB forecasts and request public-rule answers from the configured local model.'
    def add_arguments(self,parser):
        parser.add_argument('--username',required=True)
        parser.add_argument('--output')
        parser.add_argument('--skip-rag',action='store_true')
    def handle(self,*args,**options):
        try:user=get_user_model().objects.get(username=options['username'],is_active=True)
        except get_user_model().DoesNotExist:raise CommandError('Use an existing active test account. No account was changed.')
        report={'bgbb':{'passed':False},'rag':{'passed':False,'generation_tested':False}}
        self.stdout.write('BG/BB: calculating 400 synthetic histories...')
        start=perf_counter()
        try:
            base=Path(settings.BASE_DIR)/'model_artifacts'
            artifact=json.loads((base/'bgbb_parameters.json').read_text(encoding='utf-8'))
            with (base/'synthetic_weekly_history.csv').open(encoding='utf-8-sig',newline='') as f:profiles=score_csv(f,artifact)
            valid=len(profiles)==400 and all(p['status']=='scored' and len(p['p_active_week'])==4 and all(math.isfinite(v) and 0<=v<=1 for v in p['p_active_week']) and math.isfinite(p['p_any_next_horizon']) and 0<=p['p_any_next_horizon']<=1 and abs(sum(p['p_active_week'])-p['expected_active_weeks'])<1e-8 for p in profiles)
            report['bgbb']={'passed':valid,'profiles':len(profiles),'implementation':artifact.get('implementation'),'sum_expected_active_weeks':sum(p.get('expected_active_weeks',0) for p in profiles),'seconds':round(perf_counter()-start,3)}
        except Exception as exc:
            report['bgbb']['error']=type(exc).__name__+': '+str(exc)
        self.stdout.write('BG/BB: '+('PASS' if report['bgbb']['passed'] else 'FAIL'))
        if options['skip_rag']:
            report['rag']['status']='not_requested'
        else:
            self.stdout.write('RAG: checking Ollama and published knowledge...')
            availability=probe_local_model()
            report['rag'].update(availability=availability,enabled=enabled())
            if availability.get('available') and enabled():
                samples=[]
                for question,source,fact in [('До якого часу можна скасувати ранкове заняття?','cancel','21:00'),('Скільки коштує пакет із чотирьох занять?','prices','1000')]:
                    self.stdout.write('RAG request: '+question+' (may take up to 90 seconds)')
                    begin=perf_counter()
                    with override('uk'):answer=answer_question(user,question,True)
                    sources=[s['slug'] for s in answer['sources']]
                    samples.append({'question':question,'actual_mode':answer['mode'],'generation_status':answer.get('generation_status'),'answer':answer['answer'],'sources':sources,'expected_source_present':source in sources,'expected_fact_present':fact in ''.join(answer['answer'].split()),'seconds':round(perf_counter()-begin,3)})
                report['rag'].update(generation_tested=True,samples=samples,passed=all(s['actual_mode']=='rag' and s['generation_status']=='completed' and s['expected_source_present'] and s['expected_fact_present'] for s in samples))
            else:report['rag']['status']='model_unavailable_or_generation_disabled'
        report['scope']='Two public FAQ checks and numerical validity only. Human semantic review is still required. No database records or model weights changed.'
        if options['output']:
            Path(options['output']).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            self.stdout.write('Saved: '+options['output'])
        self.stdout.write(json.dumps(report,ensure_ascii=False,indent=2))
        if not report['bgbb']['passed'] or (not options['skip_rag'] and not report['rag']['passed']):
            raise CommandError('Both models are NOT confirmed. See the result above; no success is inferred from model availability alone.')

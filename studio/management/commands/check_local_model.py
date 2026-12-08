import json
from urllib.request import urlopen
from urllib.error import URLError
from django.conf import settings
from django.core.management.base import BaseCommand,CommandError
class Command(BaseCommand):
    help='Check local Ollama and installed model digest. Does not generate answers or download weights.'
    def handle(self,*args,**options):
        try:
            with urlopen('http://127.0.0.1:11434/api/tags',timeout=3) as response:data=json.loads(response.read(1000000))
        except (URLError,OSError,ValueError,TimeoutError):
            raise CommandError('Local Ollama is unavailable at 127.0.0.1:11434. Start Ollama first. No generation was performed.')
        models=[m for m in data.get('models',[]) if m.get('name')==settings.ATMOSFERA_RAG_MODEL or m.get('model')==settings.ATMOSFERA_RAG_MODEL]
        if not models:raise CommandError(f'Model {settings.ATMOSFERA_RAG_MODEL} is not installed. Use ollama pull with that model name. No generation was performed.')
        model=models[0]
        self.stdout.write(json.dumps({'model':settings.ATMOSFERA_RAG_MODEL,'digest':model.get('digest'),'size_bytes':model.get('size'),'available':True,'generation_tested':False},ensure_ascii=False,indent=2))

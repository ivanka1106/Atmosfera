from pathlib import Path
import json, struct
p=Path(__file__).resolve().parent
cat=json.loads((p/"studio/data/ui_translations_en.json").read_text(encoding='utf-8'))

locale=p/'locale/en/LC_MESSAGES';locale.mkdir(parents=True,exist_ok=True)
(locale/'django.po').write_text('msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n"Language: en\\n"\n"Plural-Forms: nplurals=2; plural=(n != 1);\\n"\n\n'+'\n\n'.join('msgid '+json.dumps(a,ensure_ascii=False)+'\nmsgstr '+json.dumps(b,ensure_ascii=False) for a,b in sorted(cat.items())))
messages={'':'Content-Type: text/plain; charset=UTF-8\nLanguage: en\nPlural-Forms: nplurals=2; plural=(n != 1);\n',**cat};keys=sorted(messages);ids=[x.encode() for x in keys];values=[messages[x].encode() for x in keys];n=len(ids);start=28+16*n
id_blob=b'';id_table=[]
for x in ids:id_table.append((len(x),start+len(id_blob)));id_blob+=x+b'\0'
value_blob=b'';value_table=[]
for x in values:value_table.append((len(x),start+len(id_blob)+len(value_blob)));value_blob+=x+b'\0'
(locale/'django.mo').write_bytes(struct.pack('<7I',0x950412de,0,n,28,28+8*n,0,0)+b''.join(struct.pack('<2I',*x) for x in id_table+value_table)+id_blob+value_blob)

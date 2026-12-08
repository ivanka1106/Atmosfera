from django import template
from django.utils.translation import gettext, get_language
import re
register=template.Library()

@register.filter
def ui_text(value):
    value=str(value)
    if not (get_language() or '').startswith('en'):return value
    translated=gettext(value)
    if translated!=value:return translated
    replacements={'Ранкова практика':'Morning practice','Ранкова йога':'Morning yoga','Основи пілатесу':'Pilates basics','Йога':'Yoga','Пілатес':'Pilates','Стретчинг':'Stretching','(Київ)':'(Kyiv time)',' за Києвом':' Kyiv time',' Тривалість: ':' Duration: ',' хв.':' min.',' Відвідувати це заняття не потрібно. Оберіть іншу дату в розкладі.':' You do not need to attend this class. Choose another date in the schedule.'}
    replacements.update({
        ' Пізнє скасування зафіксовано. Тренерка перевірить облік за правилами; автоматичного списання грошей немає.':' Late cancellation recorded. The trainer will review it under the guidelines; no automatic monetary charge was made.',
        ' Скасовано своєчасно. Заняття залишається в абонементі.':' Cancelled on time. The class credit remains in your package.'
    })
    for old,new in replacements.items():value=value.replace(old,new)
    value=re.sub(r' о (?=\d{2}:\d{2})',' at ',value)
    return value

@register.filter
def message_for_user(message,user):
    recipients=[tag for tag in message.extra_tags.split() if tag.startswith('recipient-')]
    if recipients and f'recipient-{user.pk}' not in recipients:
        return ''
    return message

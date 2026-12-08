from types import SimpleNamespace
from datetime import datetime, timezone
from .pricing import price_list
from .policies import policy

def localized_articles(articles): return list(articles)
def current_pricing_article():
    plans=price_list()['plans'];values=[str(p['amount'])+' грн' for p in plans]
    return SimpleNamespace(pk=-1,slug='prices',title='Ціни та оплата',body=f'Заняття 60 хвилин: разове {values[0]}, 4 заняття {values[1]}, 8 занять {values[2]}. Вартість 90 хвилин і спосіб оплати уточнюйте у студії. Пакети діють 35 днів від першої практики, першу дату оберіть протягом 14 днів після оплати. Одна погоджена пауза до 7 днів. Ранкове заняття можна своєчасно скасувати до 21:00 за Києвом напередодні включно. Онлайн-оплата не підключена. Оплату, паузи та повернення обліковує студія.',keywords='ціна ціни коштує вартість пакет абонемент оплата гривні',updated_at=datetime.fromisoformat(policy()['version']).replace(tzinfo=timezone.utc))

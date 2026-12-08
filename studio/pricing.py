"""Published UAH price list; payments are administered by the studio."""
PLANS=({'code':'single','visits':1,'uah':300},{'code':'four','visits':4,'uah':1000},{'code':'eight','visits':8,'uah':1800})
def price_list(language=None):
    return {'currency':'UAH','symbol':'грн','duration_minutes':60,'plans':[{'code':p['code'],'visits':p['visits'],'amount':p['uah'],'per_class':p['uah']/p['visits']} for p in PLANS]}

from django.utils.translation import gettext_lazy as _
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth import get_user_model

class ParticipantRegistrationForm(UserCreationForm):
    """Public registration only accepts credentials, never permission fields."""

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ('username',)

    def save(self, commit=True):
        user = super().save(commit=False)
        user.is_staff = False
        user.is_superuser = False
        user.is_active = True
        if commit:
            user.save()
        return user
from django import forms
from django.utils import timezone
from datetime import timedelta
from uuid import uuid4

class SessionSeriesForm(forms.Form):
    title = forms.CharField(label='Назва заняття', max_length=100, initial=_('Ранкова практика'))
    discipline = forms.CharField(label='Напрям', max_length=60, initial=_('Йога'))
    start_date = forms.DateField(label='Початок періоду', widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'))
    end_date = forms.DateField(label='Кінець періоду включно', widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'))
    weekdays = forms.MultipleChoiceField(label='Дні тижня', choices=[(str(i), x) for i, x in enumerate(['Понеділок', 'Вівторок', 'Середа', 'Четвер', 'П’ятниця', 'Субота', 'Неділя'])], widget=forms.CheckboxSelectMultiple, initial=['1', '3'])
    start_time = forms.TimeField(label='Час початку за Києвом', initial='06:00', widget=forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'))
    duration_minutes = forms.IntegerField(label='Тривалість, хвилин', min_value=15, max_value=180, initial=60)
    capacity = forms.IntegerField(label='Кількість місць', min_value=1, max_value=10, initial=10)
    request_key = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        today = timezone.localdate()
        self.fields['start_date'].initial = today
        self.fields['end_date'].initial = today + timedelta(days=28)

    def clean(self):
        data = super().clean()
        start, end = (data.get('start_date'), data.get('end_date'))
        if start and end:
            if end < start:
                self.add_error('end_date', 'Кінець періоду має бути не раніше початку.')
            elif (end - start).days > 365:
                self.add_error('end_date', 'Оберіть період не довший за 366 днів.')
            elif end < timezone.localdate():
                self.add_error('end_date', 'Для нового розкладу оберіть сьогоднішню або майбутню дату.')
            elif data.get('weekdays'):
                from .recurrence import occurrence_dates
                dates = occurrence_dates(start, end, [int(x) for x in data['weekdays']])
                if not dates:
                    self.add_error('weekdays', 'У цьому періоді немає обраних днів тижня.')
                elif dates[0] < timezone.localdate():
                    self.add_error('start_date', 'Нові заняття не можна створювати на минулі дати.')
        return data

class ExtendSeriesForm(forms.Form):
    end_date = forms.DateField(label='Продовжити до дати включно', widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'))

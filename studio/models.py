from django.utils.translation import gettext_lazy as _
import uuid
from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models

class SessionSeries(models.Model):
    title = models.CharField('Назва', max_length=100)
    discipline = models.CharField('Напрям', max_length=60)
    start_date = models.DateField('Початок')
    end_date = models.DateField('Кінець')
    weekdays = models.JSONField('Дні тижня')
    start_time = models.TimeField('Час за Києвом')
    duration_minutes = models.PositiveSmallIntegerField('Тривалість, хв', validators=[MinValueValidator(15), MaxValueValidator(180)])
    capacity = models.PositiveSmallIntegerField('Місткість', validators=[MinValueValidator(1), MaxValueValidator(10)])
    request_key = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    class Meta:
        verbose_name = 'серія занять'
        verbose_name_plural = 'серії занять'
        constraints = [models.CheckConstraint(condition=models.Q(end_date__gte=models.F('start_date')), name='studio_series_dates_ordered'), models.CheckConstraint(condition=models.Q(capacity__range=(1, 10)), name='studio_series_capacity'), models.CheckConstraint(condition=models.Q(duration_minutes__range=(15, 180)), name='studio_series_duration')]

    @property
    def weekday_labels(self):
        names = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Нд']
        return ', '.join((names[i] for i in self.weekdays))

    def __str__(self):
        return f'{self.title} · {self.weekday_labels} · {self.start_time:%H:%M}'

class Session(models.Model):

    class Status(models.TextChoices):
        SCHEDULED = ('scheduled', _('Заплановано'))
        HELD = ('held', _('Проведено'))
        CANCELLED = ('cancelled', _('Скасовано'))
    title = models.CharField('Назва', max_length=100)
    discipline = models.CharField('Напрям', max_length=60)
    day = models.DateField('Дата')
    capacity = models.PositiveSmallIntegerField('Місткість', validators=[MinValueValidator(1), MaxValueValidator(10)])
    status = models.CharField('Статус', max_length=10, choices=Status, default=Status.SCHEDULED)
    series = models.ForeignKey(SessionSeries, null=True, blank=True, on_delete=models.PROTECT, related_name='sessions', verbose_name='Серія')
    start_time = models.TimeField('Час за Києвом', null=True, blank=True)
    duration_minutes = models.PositiveSmallIntegerField('Тривалість, хв', null=True, blank=True, validators=[MinValueValidator(15), MaxValueValidator(180)])
    meeting_url = models.URLField('Приватне посилання на заняття', max_length=500, blank=True)
    demo_key = models.CharField(max_length=40, unique=True, null=True, editable=False)

    class Meta:
        verbose_name = 'заняття'
        verbose_name_plural = 'заняття'
        ordering = ('day', 'pk')
        constraints = [models.CheckConstraint(condition=models.Q(capacity__range=(1, 10)), name='studio_capacity_1_to_10'), models.UniqueConstraint(fields=['series', 'day'], name='studio_series_one_day')]

    def __str__(self):
        return f'{self.title} · {self.day}' + (f' · {self.start_time:%H:%M} (Київ)' if self.start_time else '')

class Booking(models.Model):
    booked_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    policy_version = models.CharField(max_length=30, blank=True)
    cancellation_kind = models.CharField(max_length=10, blank=True, choices=[('early','Своєчасне'),('late','Пізнє'),('legacy','Історичне')])
    cancellation_review = models.CharField(max_length=20, blank=True, choices=[('pending','Очікує обліку студією'),('recorded_used','Враховано як використане'),('restored','Заняття повернуто')])


    class Status(models.TextChoices):
        CONFIRMED = ('confirmed', _('Підтверджено'))
        CANCELLED = ('cancelled', _('Скасовано'))

    class Attendance(models.TextChoices):
        UNKNOWN = ('unknown', _('Невідомо'))
        ATTENDED = ('attended', _('Відвідано'))
        ABSENT = ('absent', _('Неявка'))
    session = models.ForeignKey(Session, on_delete=models.CASCADE, related_name='bookings')
    participant = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    status = models.CharField(max_length=10, choices=Status, default=Status.CONFIRMED)
    attendance = models.CharField(max_length=8, choices=Attendance, default=Attendance.UNKNOWN)
    feedback_status = models.CharField(max_length=7, default='unknown')

    class Meta:
        verbose_name = 'бронювання'
        verbose_name_plural = 'бронювання'
        constraints = [models.UniqueConstraint(fields=['session', 'participant'], name='studio_one_booking_per_participant')]

    def __str__(self):
        return f'{self.participant} · {self.session}'

class Observation(models.Model):
    participant = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    start = models.DateField()

class KnowledgeArticle(models.Model):
    slug = models.SlugField(unique=True)
    title = models.CharField('Тема', max_length=120)
    body = models.TextField('Відповідь')
    keywords = models.CharField('Пошукові слова через пробіл', max_length=500, blank=True)
    published = models.BooleanField('Публікувати у довідці', default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'матеріал довідки'
        verbose_name_plural = 'база знань помічника'

    def __str__(self):
        return self.title

class ClientNotification(models.Model):
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    booking = models.ForeignKey(Booking, null=True, on_delete=models.SET_NULL)
    kind = models.CharField(max_length=30)
    title = models.CharField(max_length=150)
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ('-created_at', '-pk')
        verbose_name = 'повідомлення'
        verbose_name_plural = 'повідомлення учасників'

class SupportRequest(models.Model):
    participant = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    question = models.CharField('Запитання', max_length=500)
    status = models.CharField('Статус', max_length=10, choices=[('open', 'Відкрито'), ('closed', 'Опрацьовано')], default='open')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'звернення'
        verbose_name_plural = 'звернення до студії'

class AssistantEvent(models.Model):
    participant = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    mode = models.CharField(max_length=30)
    source_slugs = models.JSONField(default=list)
    latency_ms = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

class ParticipantProfile(models.Model):
    participant = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    experience = models.CharField(_('Досвід практики'), max_length=20, choices=[('new', _('Починаю')), ('some', _('Маю досвід')), ('regular', _('Практикую регулярно'))], default='new')
    goals = models.CharField(_('Очікування від практики'), max_length=500, blank=True)
    preferred_time = models.CharField(_('Зручний час'), max_length=100, blank=True)

class PracticeFeedback(models.Model):
    booking = models.OneToOneField(Booking, on_delete=models.CASCADE, related_name='practice_feedback')
    rating = models.PositiveSmallIntegerField(_('Оцінка заняття'), null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(5)])
    participant_text = models.TextField(_('Відгук учасника'), max_length=1000, blank=True)
    trainer_text = models.TextField(_('Особистий зворотний зв’язок студії'), max_length=1000, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(rating__isnull=True) | models.Q(rating__range=(1, 5)), name='studio_feedback_rating_range')]

class PolicyRevision(models.Model):
    version = models.CharField(max_length=30)
    article_slug = models.SlugField()
    previous = models.JSONField(default=dict)
    applied = models.JSONField(default=dict)
    applied_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['version','article_slug'],name='studio_policy_article_revision')]

class BookingCancellation(models.Model):
    booking = models.ForeignKey(Booking,on_delete=models.PROTECT,related_name='cancellation_events')
    occurred_at = models.DateTimeField()
    policy_version = models.CharField(max_length=30,blank=True)
    kind = models.CharField(max_length=10,choices=[('early','Своєчасне'),('late','Пізнє'),('legacy','Історичне')])
    review = models.CharField(max_length=20,blank=True,choices=[('pending','Очікує обліку студією'),('recorded_used','Враховано як використане'),('restored','Заняття повернуто')])
    reason = models.CharField(max_length=400,blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL)
    reviewed_at = models.DateTimeField(null=True,blank=True)

class SupportMessage(models.Model):
    thread = models.ForeignKey(SupportRequest, on_delete=models.CASCADE, related_name='messages')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    is_studio = models.BooleanField(default=False)
    body = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ('created_at','pk')
        verbose_name = 'повідомлення у зверненні'
        verbose_name_plural = 'повідомлення у зверненнях'

class WeeklyObservation(models.Model):
    participant = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE)
    week_start = models.DateField('Понеділок тижня')
    available = models.BooleanField('Заняття були доступні',default=False)
    known = models.BooleanField('Облік тижня перевірено',default=False)
    data_kind = models.CharField(max_length=20,choices=[('documented','Журнал сайту'),('synthetic','Синтетичні'),('reconstructed','Відновлені записи')])
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL,null=True,on_delete=models.SET_NULL,related_name='weekly_reviews')
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['participant','week_start'],name='studio_participant_week_unique')]
        ordering=('participant_id','week_start')
        verbose_name='перевірений тиждень спостереження'
        verbose_name_plural='тижні спостереження'

class AssistantConfiguration(models.Model):
    """Singleton: explicit staff override of the local generation switch."""
    id = models.PositiveSmallIntegerField(primary_key=True,default=1,editable=False)
    enabled = models.BooleanField(default=False)
    last_check = models.JSONField(default=dict,blank=True)
    checked_at = models.DateTimeField(null=True,blank=True)
    last_generation = models.JSONField(default=dict,blank=True)
    generation_checked_at = models.DateTimeField(null=True,blank=True)
    class Meta:
        verbose_name='налаштування локального помічника'
        verbose_name_plural='налаштування локального помічника'
        constraints=[models.CheckConstraint(condition=models.Q(id=1),name='studio_assistant_singleton')]

from django import forms
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib import messages
from django.shortcuts import get_object_or_404,redirect
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.db import transaction
from .models import BookingCancellation

class ReviewForm(forms.Form):
    review=forms.ChoiceField(choices=[('recorded_used','Враховано як використане'),('restored','Заняття повернуто')])
    reason=forms.CharField(max_length=400)

@staff_member_required
@require_POST
@transaction.atomic
def cancellation_review(request,pk):
    event=get_object_or_404(BookingCancellation.objects.select_for_update(),pk=pk,kind='late')
    form=ReviewForm(request.POST)
    if not form.is_valid():
        messages.error(request,'Оберіть результат і вкажіть причину до 400 символів.');return redirect('dashboard')
    # One final decision per event. Correcting it requires a separate documented support process.
    if event.review!='pending':
        messages.info(request,'Це скасування вже опрацьовано.');return redirect('dashboard')
    event.review=form.cleaned_data['review'];event.reason=form.cleaned_data['reason'];event.reviewed_by=request.user;event.reviewed_at=timezone.now();event.save()
    booking=event.booking
    if booking.status=='cancelled' and booking.cancelled_at==event.occurred_at:
        booking.cancellation_review=event.review;booking.save(update_fields=['cancellation_review'])
    messages.success(request,'Рішення збережено в журналі. Автоматичної грошової операції не виконувалося.')
    return redirect('dashboard')

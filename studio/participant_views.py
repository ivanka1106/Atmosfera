from django.utils.translation import gettext_lazy as _
from django import forms
from django.contrib.auth.decorators import login_required
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import get_object_or_404, render, redirect
from django.views.decorators.http import require_http_methods
from django.contrib import messages
from .models import BookingCancellation, ParticipantProfile, PracticeFeedback, Booking, Session

class ProfileForm(forms.ModelForm):

    class Meta:
        model = ParticipantProfile
        fields = ['experience', 'goals', 'preferred_time']
        widgets = {'goals': forms.Textarea(attrs={'rows': 3})}

class FeedbackForm(forms.ModelForm):

    class Meta:
        model = PracticeFeedback
        fields = ['rating', 'participant_text']
        widgets = {'participant_text': forms.Textarea(attrs={'rows': 4})}

class TrainerFeedbackForm(forms.ModelForm):

    class Meta:
        model = PracticeFeedback
        fields = ['trainer_text']
        widgets = {'trainer_text': forms.Textarea(attrs={'rows': 4})}

@login_required
@require_http_methods(['GET', 'POST'])
def profile(request):
    if request.user.is_staff: return redirect('participants')
    instance = ParticipantProfile.objects.filter(participant=request.user).first()
    form = ProfileForm(request.POST if request.method == 'POST' else None, instance=instance)
    if request.method == 'POST' and form.is_valid():
        obj = form.save(commit=False)
        obj.participant = request.user
        obj.save()
        messages.success(request, _('Анкету збережено.'))
        return redirect('profile')
    return render(request, 'studio/profile.html', {'cancellations':BookingCancellation.objects.filter(booking__participant=request.user).select_related('booking__session').order_by('-occurred_at'), 'form': form, 'bookings': Booking.objects.filter(participant=request.user).select_related('session').order_by('-session__day', '-pk')})

@login_required
@require_http_methods(['GET', 'POST'])
def feedback(request, pk):
    booking = get_object_or_404(Booking, pk=pk, participant=request.user, status='confirmed', attendance='attended', session__status='held')
    instance = PracticeFeedback.objects.filter(booking=booking).first()
    form = FeedbackForm(request.POST if request.method == 'POST' else None, instance=instance)
    if request.method == 'POST' and form.is_valid():
        obj = form.save(commit=False)
        obj.booking = booking
        obj.save()
        messages.success(request, _('Відгук збережено.'))
        return redirect('profile')
    return render(request, 'studio/feedback.html', {'form': form, 'booking': booking, 'trainer_text': instance.trainer_text if instance else ''})

@staff_member_required
@require_http_methods(['GET', 'POST'])
def trainer_feedback(request, pk):
    booking = get_object_or_404(Booking, pk=pk, status='confirmed', attendance='attended', session__status='held')
    instance = PracticeFeedback.objects.filter(booking=booking).first()
    form = TrainerFeedbackForm(request.POST if request.method == 'POST' else None, instance=instance)
    if request.method == 'POST' and form.is_valid():
        obj = form.save(commit=False)
        obj.booking = booking
        obj.save()
        booking.feedback_status = 'yes' if obj.trainer_text.strip() else 'unknown'
        booking.save(update_fields=['feedback_status'])
        messages.success(request, _('Зворотний зв’язок збережено.'))
        return redirect('dashboard')
    return render(request, 'studio/feedback.html', {'form': form, 'booking': booking, 'participant_text': instance.participant_text if instance else ''})

@login_required
@require_http_methods(['GET'])
def meeting(request, pk):
    session = get_object_or_404(Session, pk=pk, status='scheduled')
    if not request.user.is_staff:
        get_object_or_404(Booking, session=session, participant=request.user, status='confirmed')
    return render(request, 'studio/meeting.html', {'session': session, 'safe_url': session.meeting_url if session.meeting_url.startswith(('https://', 'http://')) else ''})

# Deferred rendering also allows the four main pages to compose these sections.
from django.template.response import TemplateResponse as render

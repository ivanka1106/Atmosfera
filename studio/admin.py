from django.contrib import admin
from .models import Session, Booking

admin.site.site_header = 'Atmosfera · керування студією'


@admin.register(Session)
class SessionAdmin(admin.ModelAdmin):
    list_display = ('title', 'discipline', 'day', 'start_time', 'capacity', 'status')
    list_filter = ('status', 'discipline')
    search_fields = ('title',)
    def get_readonly_fields(self, request, obj=None):
        return ('status', 'title', 'discipline', 'day', 'start_time', 'duration_minutes', 'capacity', 'series') if obj else ('status',)
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ('session', 'participant', 'status', 'attendance')
    list_filter = ('status', 'attendance')
    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False


from .models import KnowledgeArticle, ClientNotification, SupportRequest

@admin.register(KnowledgeArticle)
class KnowledgeArticleAdmin(admin.ModelAdmin):
    list_display=('title','published','updated_at')
    list_filter=('published',)
    search_fields=('title','body','keywords')
    prepopulated_fields={'slug':('title',)}

@admin.register(SupportRequest)
class SupportRequestAdmin(admin.ModelAdmin):
    list_display=('participant','question','status','created_at')
    list_filter=('status',)
    readonly_fields=('participant','question','created_at')
    def has_add_permission(self,request):return False
    def has_delete_permission(self,request,obj=None):return False

from .models import PolicyRevision
@admin.register(PolicyRevision)
class PolicyRevisionAdmin(admin.ModelAdmin):
    list_display=('version','article_slug','applied_at')
    def has_add_permission(self,request):return False
    def has_change_permission(self,request,obj=None):return False
    def has_delete_permission(self,request,obj=None):return False

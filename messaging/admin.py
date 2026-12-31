from django.contrib import admin

from messaging.models import Conversation, InboundMessage


@admin.register(InboundMessage)
class InboundMessageAdmin(admin.ModelAdmin):
    list_display = ["external_id", "phone", "farm", "status", "created_at"]
    list_filter = ["status", "farm"]
    search_fields = ["external_id", "phone", "original_text", "transcription"]
    readonly_fields = ["created_at"]


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ["farm_user", "state", "pending_field", "updated_at"]
    list_filter = ["state"]

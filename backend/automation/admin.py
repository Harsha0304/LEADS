from django.contrib import admin

from .models import AutomationSettings, CampaignRule, IncentivePlan, Notification

admin.site.register(AutomationSettings)
admin.site.register(CampaignRule)
admin.site.register(IncentivePlan)
admin.site.register(Notification)

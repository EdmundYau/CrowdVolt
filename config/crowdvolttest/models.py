from django.db import models

# Create your models here.
from django.contrib.auth.models import User

class Event(models.Model):
    name = models.CharField(max_length=100)
    date = models.DateTimeField()
    total_tickets = models.IntegerField()
    tickets_available = models.IntegerField()

class Ticket(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    quantity = models.IntegerField()
    booked_at = models.DateTimeField(auto_now_add=True)

class RefundLog(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField()
    refunded_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ["-refunded_at"]

    def __str__(self):
        return f"Refund: {self.user.username} - {self.quantity} ticket(s) for {self.event.name}"
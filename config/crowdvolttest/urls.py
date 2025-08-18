from django.urls import path
from .views import list_events, book_ticket, book_ticket_insecure, refund_ticket, refund_tickets_batch_with_savepoints, refund_tickets_batch_without_savepoints

urlpatterns = [
    path('api/events/', list_events, name='list_events'),
    path('api/book/', book_ticket, name='book_ticket'),
    path('api/bookinsecure/', book_ticket_insecure, name= "book_ticket_insecure"),
    path('api/refund/', refund_ticket, name="refund_ticket"),
    path('api/refund-batch-savepoints/', refund_tickets_batch_with_savepoints, name="refund_batch_savepoints"),
    path('api/refund-batch-no-savepoints/', refund_tickets_batch_without_savepoints, name="refund_batch_no_savepoints"),
]
from django.test import TransactionTestCase
from django.contrib.auth.models import User
from crowdvolttest.models import Event, Ticket, RefundLog
from rest_framework.test import APIClient
from django.utils import timezone
from django.db import transaction
from unittest.mock import patch
import django.db.models

class RefundRollbackTest(TransactionTestCase):

    def setUp(self):
        self.user = User.objects.create_user(username="testuser", password="testpass")

        self.event = Event.objects.create(
            name="Test Concert",
            date=timezone.now(),
            total_tickets=10,
            tickets_available=5  #
        )

        self.ticket = Ticket.objects.create(
            user=self.user,
            event=self.event,
            quantity=2
        )

        transaction.commit()

        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_refund_rollback_on_event_save_error(self):
        '''rollback on event save '''
        

        initial_tickets_available = self.event.tickets_available
        initial_ticket_count = Ticket.objects.count()
        initial_refund_log_count = RefundLog.objects.count()
        
        # Event.save() raise an exception after ticket deletion
        with patch.object(Event, 'save', side_effect=Exception("Database error during event save")):
            
            response = self.client.post(
                "/api/refund/",
                {"booking_id": self.ticket.id},
                format="json"
            )
            
            # should return response error 
            self.assertEqual(response.status_code, 500)
            self.assertIn("error", response.json())
        
        # ticket should still exist because of rollback
        self.assertTrue(Ticket.objects.filter(id=self.ticket.id).exists())
        self.assertEqual(Ticket.objects.count(), initial_ticket_count)
        
        # the event should not add another quantity to tickets 
        self.event.refresh_from_db()
        self.assertEqual(self.event.tickets_available, initial_tickets_available)
        
        # no refund log should have been created 
        self.assertEqual(RefundLog.objects.count(), initial_refund_log_count)

    def test_refund_rollback_on_refund_log_error(self):
        '''rollback when we insert a refundlog object'''
        
        
        initial_tickets_available = self.event.tickets_available
        initial_ticket_count = Ticket.objects.count()
        
        # RefundLog.objects.create() raise an exception after refund log insert
        with patch.object(RefundLog.objects, 'create', side_effect=Exception("Database error during log creation")):
            
            response = self.client.post(
                "/api/refund/",
                {"booking_id": self.ticket.id},
                format="json"
            )
            
            # should return response error 
            self.assertEqual(response.status_code, 500)
            self.assertIn("error", response.json())
        
        # Verify rollback: ticket should still exist
        self.assertTrue(Ticket.objects.filter(id=self.ticket.id).exists())
        self.assertEqual(Ticket.objects.count(), initial_ticket_count)
        
        # Event tickets_available should be unchanged
        self.event.refresh_from_db()
        self.assertEqual(self.event.tickets_available, initial_tickets_available)

    def test_refund_success_all_steps_complete(self):
        '''successful refund completes all steps'''
        

        initial_tickets_available = self.event.tickets_available
        ticket_quantity = self.ticket.quantity
        
        response = self.client.post(
            "/api/refund/",
            {"booking_id": self.ticket.id},
            format="json"
        )
        
        # should succeed 
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["message"], "Refund processed successfully")
        
        # ticket should be deleted 
        self.assertFalse(Ticket.objects.filter(id=self.ticket.id).exists())
        
        # tickets should be added back to event
        self.event.refresh_from_db()
        self.assertEqual(
            self.event.tickets_available, 
            initial_tickets_available + ticket_quantity
        )
        
        # refund log should be created 
        refund_log = RefundLog.objects.filter(user=self.user, event=self.event).first()
        self.assertIsNotNone(refund_log)
        self.assertEqual(refund_log.quantity, ticket_quantity)

    def test_refund_nonexistent_ticket(self):
        '''refund with non-existent ticket ID'''
        
        response = self.client.post(
            "/api/refund/",
            {"booking_id": 99999},  
            format="json"
        )
        
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"], "Ticket not found")

    def test_refund_other_users_ticket(self):
        '''user cannot refund another user's ticket'''
        
        # another user and ticket 
        other_user = User.objects.create_user(username="otheruser", password="otherpass")
        other_ticket = Ticket.objects.create(
            user=other_user,
            event=self.event,
            quantity=1
        )
        
        response = self.client.post(
            "/api/refund/",
            {"booking_id": other_ticket.id},
            format="json"
        )
        
        # should not find ticket so error 
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"], "Ticket not found")
        
        # other user should ticket should exist 
        self.assertTrue(Ticket.objects.filter(id=other_ticket.id).exists())
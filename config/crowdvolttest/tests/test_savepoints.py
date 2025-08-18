from django.test import TransactionTestCase
from django.contrib.auth.models import User
from crowdvolttest.models import Event, Ticket, RefundLog
from rest_framework.test import APIClient
from django.utils import timezone
from django.db import transaction

class SavepointTest(TransactionTestCase):

    def setUp(self):
        self.user = User.objects.create_user(username="testuser", password="testpass")
        self.other_user = User.objects.create_user(username="otheruser", password="otherpass")

        # events 
        self.event1 = Event.objects.create(
            name="Concert A",
            date=timezone.now(),
            total_tickets=100,
            tickets_available=50
        )
        
        self.event2 = Event.objects.create(
            name="Concert B", 
            date=timezone.now(),
            total_tickets=100,
            tickets_available=30
        )

        # tickets for users 
        self.ticket1 = Ticket.objects.create(user=self.user, event=self.event1, quantity=2)
        self.ticket2 = Ticket.objects.create(user=self.user, event=self.event1, quantity=3)
        self.ticket3 = Ticket.objects.create(user=self.user, event=self.event2, quantity=1)
        
        # other users ticket
        self.other_ticket = Ticket.objects.create(user=self.other_user, event=self.event1, quantity=1)

        transaction.commit()

        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_batch_refund_all_successful_with_savepoints(self):
        '''refund where all tickets succeed'''
        
        initial_event1_tickets = self.event1.tickets_available
        initial_event2_tickets = self.event2.tickets_available
        
        response = self.client.post(
            "/api/refund-batch-savepoints/",
            {"ticket_ids": [self.ticket1.id, self.ticket2.id, self.ticket3.id]},
            format="json"
        )
        
        self.assertEqual(response.status_code, 200)
        data = response.json()
        
        # total should be 3 because of 3 tickets, should all be successful because from same user nothing wrong
        # ticket 1 is 2 qty, ticket 2 is 3 qty, ticket 3 is 1 qty so should be 6
        self.assertEqual(data["summary"]["total_requested"], 3)
        self.assertEqual(data["summary"]["successful_count"], 3)
        self.assertEqual(data["summary"]["failed_count"], 0)
        self.assertEqual(data["summary"]["total_tickets_refunded"], 6)  
        
        # tickets should have been deleted
        self.assertFalse(Ticket.objects.filter(id=self.ticket1.id).exists())
        self.assertFalse(Ticket.objects.filter(id=self.ticket2.id).exists())
        self.assertFalse(Ticket.objects.filter(id=self.ticket3.id).exists())
        
        # event1 should have gotten back up by 5 from tickets 1 and 2 
        # event2 should have gotten back up by 1 from tickets 3
        self.event1.refresh_from_db()
        self.event2.refresh_from_db()
        self.assertEqual(self.event1.tickets_available, initial_event1_tickets + 5) 
        self.assertEqual(self.event2.tickets_available, initial_event2_tickets + 1)
        
        # see if refund log was created 
        self.assertEqual(RefundLog.objects.filter(user=self.user).count(), 3)

    def test_batch_refund_partial_failure_with_savepoints(self):
        '''refund where some tickets fail and only successful ones go on'''
        
        # intial state
        initial_event1_tickets = self.event1.tickets_available
        
        # has valid tickets, invalid tickets, and other users tickets 
        response = self.client.post(
            "/api/refund-batch-savepoints/",
            {"ticket_ids": [self.ticket1.id, 99999, self.ticket2.id, self.other_ticket.id]},
            format="json"
        )
        
        self.assertEqual(response.status_code, 207) 
        data = response.json()
        
        # 2 success from ticket 1 and ticket 2, fails from 99999 and other users ticket 
        self.assertEqual(data["summary"]["total_requested"], 4)
        self.assertEqual(data["summary"]["successful_count"], 2) 
        self.assertEqual(data["summary"]["failed_count"], 2)     
        self.assertEqual(data["summary"]["total_tickets_refunded"], 5)  # 2+3
        
        # check for successful refunds
        successful_ids = [r["ticket_id"] for r in data["successful_refunds"]]
        self.assertIn(self.ticket1.id, successful_ids)
        self.assertIn(self.ticket2.id, successful_ids)
        
        # check for the failed refunds 
        failed_ids = [r["ticket_id"] for r in data["failed_refunds"]]
        self.assertIn(99999, failed_ids)
        self.assertIn(self.other_ticket.id, failed_ids)
        
        # verify database states other users should still be there because its someone elses ticket 
        self.assertFalse(Ticket.objects.filter(id=self.ticket1.id).exists())
        self.assertFalse(Ticket.objects.filter(id=self.ticket2.id).exists())
        self.assertTrue(Ticket.objects.filter(id=self.other_ticket.id).exists())  
        
        # events should go back fro the successful events like event 1 from ticket 1 and 2 
        self.event1.refresh_from_db()
        self.assertEqual(self.event1.tickets_available, initial_event1_tickets + 5)  # 2+3
        
        # check how many refund logs 
        self.assertEqual(RefundLog.objects.filter(user=self.user).count(), 2)

    def test_batch_refund_all_fail_with_savepoints(self):
        ''' refund where all tickets fail with savepoints '''
        
        response = self.client.post(
            "/api/refund-batch-savepoints/",
            {"ticket_ids": [99999, 99998, self.other_ticket.id]},  
            format="json"
        )
        
        self.assertEqual(response.status_code, 400)
        data = response.json()
        
        # should all fail 
        self.assertEqual(data["summary"]["total_requested"], 3)
        self.assertEqual(data["summary"]["successful_count"], 0)
        self.assertEqual(data["summary"]["failed_count"], 3)
        self.assertEqual(data["summary"]["total_tickets_refunded"], 0)
        
        # nothing should change
        self.assertTrue(Ticket.objects.filter(id=self.other_ticket.id).exists())
        self.assertEqual(RefundLog.objects.filter(user=self.user).count(), 0)

    def test_batch_refund_without_savepoints_all_or_nothing(self):
        '''comparing without savepoints, any failure rolls back everything'''
        
        
        initial_tickets_count = Ticket.objects.count()
        initial_refund_logs = RefundLog.objects.count()
        
        # valid and invalid tickets 
        response = self.client.post(
            "/api/refund-batch-no-savepoints/",
            {"ticket_ids": [self.ticket1.id, 99999, self.ticket2.id]},  # One invalid
            format="json"
        )
        
        # should be 404 because everything failed 
        self.assertEqual(response.status_code, 404)  
        
        # no tickets should have been refunded 
        self.assertTrue(Ticket.objects.filter(id=self.ticket1.id).exists())
        self.assertTrue(Ticket.objects.filter(id=self.ticket2.id).exists())
        self.assertEqual(Ticket.objects.count(), initial_tickets_count)
        self.assertEqual(RefundLog.objects.count(), initial_refund_logs)

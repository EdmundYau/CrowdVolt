from django.test import TransactionTestCase  
from django.contrib.auth.models import User
from crowdvolttest.models import Event, Ticket
from rest_framework.test import APIClient
import threading
import time
from django.utils import timezone
from django.db import transaction

class TicketRaceConditionTest(TransactionTestCase):  

    def setUp(self):
        self.user = User.objects.create_user(username="edmundyau", password="1503year")

        
        self.event = Event.objects.create(
            name="Concert",
            date=timezone.now(),     
            total_tickets=1,          
            tickets_available=1       
        )


        transaction.commit()

        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def book_insecure(self, results, idx):
        '''insecure endpoint'''
        # new client for each thread 
        client = APIClient()
        client.force_authenticate(user=self.user)
        
        response = client.post(
            "/api/bookinsecure/",
            {"event_id": self.event.id, "quantity": 1},
            format="json",
        )
        results[idx] = response.json()

    def book_secure(self, results, idx):
        '''secure endpoint'''
        # new client for each thread 
        client = APIClient()
        client.force_authenticate(user=self.user)
        
        response = client.post(
            "/api/book/",
            {"event_id": self.event.id, "quantity": 1},
            format="json",
        )
        results[idx] = response.json()

    def test_race_condition_insecure(self):
        '''overselling tickets'''

        results = {}

        # run two threads at same time
        t1 = threading.Thread(target=self.book_insecure, args=(results, 1))
        t2 = threading.Thread(target=self.book_insecure, args=(results, 2))

        t1.start()
        t2.start()
        t1.join()
        t2.join()

        print("Insecure Results:", results)

        # both should have succeeded
        self.assertEqual(len(Ticket.objects.all()), 2)
        self.event.refresh_from_db()
        self.assertLess(self.event.tickets_available, 0)

    def test_race_condition_secure(self):
        '''prevents from overselling'''

        # reset event for next test case 
        self.event.tickets_available = 1
        self.event.save()
        transaction.commit()  

        results = {}
        t1 = threading.Thread(target=self.book_secure, args=(results, 1))
        t2 = threading.Thread(target=self.book_secure, args=(results, 2))

        t1.start()
        t2.start()
        t1.join()
        t2.join()

        print("Secure Results:", results)

        # only one booking should succeed 
        self.assertEqual(len(Ticket.objects.all()), 1)
        self.event.refresh_from_db()
        self.assertGreaterEqual(self.event.tickets_available, 0)
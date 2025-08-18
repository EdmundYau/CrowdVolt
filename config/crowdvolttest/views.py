from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from django.db import transaction
from .models import Event, Ticket, RefundLog
from django.db.models import F  
from .serializers import EventSerializer, TicketSerializer
from django.db.utils import OperationalError
import time
import random


@api_view(['GET'])
def list_events(request):
    events = Event.objects.all()
    serializer = EventSerializer(events, many=True)
    return Response(serializer.data)

@api_view(['GET'])
def list_events(request):
    tickets = Ticket.objects.all()
    serializer = TicketSerializer(tickets, many=True)
    return Response(serializer.data)

@api_view(['POST'])
@permission_classes([IsAuthenticated])
@transaction.atomic
def book_ticket(request):
    event_id = request.data.get("event_id")
    qty = int(request.data.get("quantity", 0))

    try:
        # row lock for an event
        event = Event.objects.select_for_update().get(id=event_id)

        if event.tickets_available < qty:
            return Response({"error": "Not enough tickets"}, status=status.HTTP_400_BAD_REQUEST)

        # simulate the race condition
        Ticket.objects.create(user=request.user, event=event, quantity=qty)
        event.tickets_available -= qty
        event.save()

        return Response({"message": "Tickets booked successfully"}, status=status.HTTP_200_OK)

    except Event.DoesNotExist:
        return Response({"error": "Event not found"}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def book_ticket_insecure(request):
    event_id = request.data.get("event_id")
    qty = int(request.data.get("quantity", 0))

    try:
        # no row lock for an event
        event = Event.objects.get(id=event_id)


        if event.tickets_available < qty:
            return Response({"error": "Not enough tickets"}, status=status.HTTP_400_BAD_REQUEST)


        Ticket.objects.create(user=request.user, event=event, quantity=qty)

        event.tickets_available = event.tickets_available - qty
        event.save()

        return Response({"message": "Tickets booked successfully"}, status=status.HTTP_200_OK)

    except Event.DoesNotExist:
        return Response({"error": "Event not found"}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    
@api_view(['POST'])
@permission_classes([IsAuthenticated])
@transaction.atomic
def refund_ticket(request):
    booking_id = request.data.get("booking_id")

    try:
        # lock ticket row
        ticket = Ticket.objects.select_for_update().select_related("event").get(id=booking_id, user=request.user)
        event = ticket.event

        qty = ticket.quantity

        # delete ticket 
        ticket.delete()

        # add tickets back to the event and lock the event row 
        event = Event.objects.select_for_update().get(id=event.id)
        event.tickets_available += qty
        event.save()

        # log the refund 
        RefundLog.objects.create(user=request.user, event=event, quantity=qty)

        return Response({"message": "Refund processed successfully"}, status=status.HTTP_200_OK)

    except Ticket.DoesNotExist:
        return Response({"error": "Ticket not found"}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        # forces rollback 
        transaction.set_rollback(True)
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    

@api_view(['POST'])
@permission_classes([IsAuthenticated])
@transaction.atomic
def refund_tickets_batch_with_savepoints(request):
    ticket_ids = request.data.get("ticket_ids", [])
    
    if not ticket_ids:
        return Response({"error": "No ticket IDs provided"}, status=status.HTTP_400_BAD_REQUEST)
    
    results = {
        "successful_refunds": [],
        "failed_refunds": [],
        "summary": {}
    }
    
    total_tickets_refunded = 0
    
    for ticket_id in ticket_ids:
        # save point for each indiviual ticket 
        savepoint_id = transaction.savepoint()
        # similar to refund_ticket
        try:
            ticket = Ticket.objects.select_for_update().select_related("event").get(
                id=ticket_id, user=request.user
            )
            event = ticket.event
            qty = ticket.quantity
            
            event = Event.objects.select_for_update().get(id=event.id)
            
            ticket.delete()
            
            event.tickets_available += qty
            event.save()
            
            refund_log = RefundLog.objects.create(
                user=request.user, 
                event=event, 
                quantity=qty
            )
            
            #  the refund succeeded then we should commit the savepoint
            transaction.savepoint_commit(savepoint_id)
            
            results["successful_refunds"].append({
                "ticket_id": ticket_id,
                "quantity": qty,
                "event_name": event.name,
                "refund_log_id": refund_log.id
            })
            
            total_tickets_refunded += qty
            
        except Ticket.DoesNotExist:
            # roll back this individual refund
            transaction.savepoint_rollback(savepoint_id)
            results["failed_refunds"].append({
                "ticket_id": ticket_id,
                "error": "Ticket not found or not owned by user"
            })
            
        except Exception as e:
            # roll back this individual refund on any error
            transaction.savepoint_rollback(savepoint_id)
            results["failed_refunds"].append({
                "ticket_id": ticket_id,
                "error": str(e)
            })
    
    # response summary
    results["summary"] = {
        "total_requested": len(ticket_ids),
        "successful_count": len(results["successful_refunds"]),
        "failed_count": len(results["failed_refunds"]),
        "total_tickets_refunded": total_tickets_refunded
    }
    
    # response status
    if results["summary"]["successful_count"] > 0:
        if results["summary"]["failed_count"] == 0:
            status_code = status.HTTP_200_OK
            message = "All refunds processed successfully"
        else:
            #this is partial success
            status_code = status.HTTP_207_MULTI_STATUS  
            message = "Batch refund completed with some failures"
    else:
        status_code = status.HTTP_400_BAD_REQUEST
        message = "All refunds failed"
    
    results["message"] = message
    return Response(results, status=status_code)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def refund_tickets_batch_without_savepoints(request):
    ticket_ids = request.data.get("ticket_ids", [])
    
    if not ticket_ids:
        return Response({"error": "No ticket IDs provided"}, status=status.HTTP_400_BAD_REQUEST)

    try:
        # similar to refund ticket but all or nothing
        with transaction.atomic():  
            results = {"successful_refunds": []}
            total_tickets_refunded = 0
            
            for ticket_id in ticket_ids:
                ticket = Ticket.objects.select_for_update().select_related("event").get(
                    id=ticket_id, user=request.user
                )
                event = ticket.event
                qty = ticket.quantity
                
            
                event = Event.objects.select_for_update().get(id=event.id)
                
            
                ticket.delete()
                event.tickets_available += qty
                event.save()
                
                refund_log = RefundLog.objects.create(
                    user=request.user, 
                    event=event, 
                    quantity=qty
                )
                
                results["successful_refunds"].append({
                    "ticket_id": ticket_id,
                    "quantity": qty,
                    "event_name": event.name,
                    "refund_log_id": refund_log.id
                })
                
                total_tickets_refunded += qty
            
            results["summary"] = {
                "total_requested": len(ticket_ids),
                "successful_count": len(results["successful_refunds"]),
                "failed_count": 0,
                "total_tickets_refunded": total_tickets_refunded
            }
            results["message"] = "All refunds processed successfully"
            
            return Response(results, status=status.HTTP_200_OK)
    
    except Ticket.DoesNotExist:
        return Response({
            "error": "One or more tickets not found - no refunds processed",
            "summary": {"total_requested": len(ticket_ids), "successful_count": 0, "failed_count": len(ticket_ids)}
        }, status=status.HTTP_404_NOT_FOUND)
        
    except Exception as e:
        return Response({
            "error": f"Batch refund failed - no refunds processed: {str(e)}",
            "summary": {"total_requested": len(ticket_ids), "successful_count": 0, "failed_count": len(ticket_ids)}
        }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

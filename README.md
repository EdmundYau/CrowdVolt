# CrowdVolt – Database Transaction Examples  

---

## Features  
- **Race Condition**  
  - Shows what happens when two users try to book the same ticket at the same time.  
  - Includes both insecure (`bookinsecure`) and secure (`book`) endpoints.  

- **Rollback on Error**  
  - Ensures that if part of a refund process fails (e.g., updating the event), all changes roll back.  

- **Savepoints**  
  - Demonstrates partial rollbacks within a larger transaction, where one operation can fail but the others still succeed.  

---

## Running the Tests  

All examples are tested using Django’s test runner.  
Make sure you’re inside the **`config`** directory before running commands.  

```bash
# 1. Test Race Conditions
python manage.py test crowdvolttest.tests.test_race_condition --keepdb  

# 2. Test Rollback Behavior
python manage.py test crowdvolttest.tests.test_refund_rollback --keepdb  

# 3. Test Savepoints
python manage.py test crowdvolttest.tests.test_savepoints --keepdb  

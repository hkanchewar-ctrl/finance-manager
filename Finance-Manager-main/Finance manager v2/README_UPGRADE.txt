PERSONAL FINANCE MANAGER - UPGRADED VERSION

WHAT CHANGED
- Dashboard Balance now uses Opening Balance + all recorded credits - debits - expenses.
- Income is calculated from actual Credit transactions (Borrowing is not counted as earned income).
- Expenses are calculated from Expense transactions.
- Savings is calculated as selected-period Income minus selected-period Expenses.
- Added a Set Opening Balance action on the dashboard.
- Added Edit controls to the Transactions page for date, amount, category, person/entity and note.
- Deleting a transaction also removes its linked Udhaar record.
- Database path is resolved relative to this Python file, preventing accidental creation of a second empty DB when PyCharm uses a different working directory.
- Existing blue/dark design, database tables, and existing records are retained.

RUN
1. Extract the ZIP.
2. Open the "Finance manager v2" folder in PyCharm.
3. In the PyCharm terminal run:
   pip install customtkinter matplotlib
4. Run:
   python finance_manager_modern.py

NOTES
- matplotlib is optional for charts; customtkinter is required.
- The existing finance_manager.db is included in the ZIP. Keep a separate backup before entering new data.
- On the Dashboard, use "Set Opening Balance" to enter the cash/bank amount you had before the transactions recorded in this app.
- Record earned money using Add Transaction > Credit > Apna Paisa.
- Record loans received using Add Transaction > Credit > Borrowing. Borrowing affects cash balance but is not counted as income.
- Record spending using Add Transaction > Expense.
- Record repayments or money lent using Add Transaction > Debit.
- The Budget page's Monthly Income field is a planning figure; actual dashboard income comes from recorded Credit transactions.

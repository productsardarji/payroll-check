-- Load the sample businesses. Used by backtest/run_backtest.py and by the Scorecard in index.html.
-- kind, series and desc_varies are answer-key labels for the miss analysis only. The forecast rules never read them.
CREATE OR REPLACE TABLE businesses AS SELECT * FROM read_csv('backtest/data/businesses.csv', header = true, columns = {
  'business_id': 'VARCHAR', 'name': 'VARCHAR', 'segment': 'VARCHAR', 'staff': 'INTEGER', 'pay_schedule': 'VARCHAR',
  'pay_run': 'DOUBLE', 'pay_anchor': 'DATE', 'buffer': 'DOUBLE', 'opening_balance': 'DOUBLE',
  'payroll_desc_varies': 'INTEGER', 'supplier_desc_varies': 'INTEGER', 'card_desc_varies': 'INTEGER', 'has_quarterly_bill': 'INTEGER'});

CREATE OR REPLACE TABLE transactions AS SELECT * FROM read_csv('backtest/data/transactions.csv', header = true, columns = {
  'business_id': 'VARCHAR', 'date': 'DATE', 'description': 'VARCHAR', 'amount': 'DOUBLE', 'category': 'VARCHAR',
  'kind': 'VARCHAR', 'series': 'VARCHAR', 'desc_varies': 'INTEGER', 'imported_on': 'DATE', 'categorized_on': 'DATE',
  'removed_on': 'DATE', 'is_dup_import': 'INTEGER'});

CREATE OR REPLACE TABLE invoices AS SELECT * FROM read_csv('backtest/data/invoices.csv', header = true, columns = {
  'business_id': 'VARCHAR', 'invoice_id': 'VARCHAR', 'customer': 'VARCHAR', 'amount': 'DOUBLE',
  'issued_on': 'DATE', 'due_date': 'DATE', 'paid_date': 'DATE'});

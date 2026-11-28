// Public business metadata from the frozen synthetic schema.
const businessSchema = {
  "account_contracts": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "customer_id",
      "type": "integer",
      "references": "customers.id"
    },
    {
      "name": "start_date",
      "type": "date"
    },
    {
      "name": "end_date",
      "type": "date"
    }
  ],
  "brands": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "supplier_id",
      "type": "integer",
      "references": "suppliers.id"
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "budgets": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "department_id",
      "type": "integer",
      "references": "departments.id"
    },
    {
      "name": "account_id",
      "type": "integer",
      "references": "ledger_accounts.id"
    },
    {
      "name": "amount",
      "type": "numeric(12,2)"
    }
  ],
  "campaigns": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "channel_id",
      "type": "integer",
      "references": "sales_channels.id"
    },
    {
      "name": "name",
      "type": "text"
    },
    {
      "name": "budget",
      "type": "numeric(12,2)"
    }
  ],
  "carriers": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "countries": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "region_id",
      "type": "integer",
      "references": "regions.id"
    },
    {
      "name": "currency_id",
      "type": "integer",
      "references": "currencies.id"
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "credit_notes": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "invoice_id",
      "type": "integer",
      "references": "invoices.id"
    },
    {
      "name": "event_date",
      "type": "date"
    },
    {
      "name": "amount",
      "type": "numeric(12,2)"
    }
  ],
  "currencies": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "code",
      "type": "text"
    }
  ],
  "customer_addresses": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "customer_id",
      "type": "integer",
      "references": "customers.id"
    },
    {
      "name": "country_id",
      "type": "integer",
      "references": "countries.id"
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "customer_contacts": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "customer_id",
      "type": "integer",
      "references": "customers.id"
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "customer_segments": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "customers": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "territory_id",
      "type": "integer",
      "references": "territories.id"
    },
    {
      "name": "segment_id",
      "type": "integer",
      "references": "customer_segments.id"
    },
    {
      "name": "owner_id",
      "type": "integer",
      "references": "employees.id"
    },
    {
      "name": "name",
      "type": "text"
    },
    {
      "name": "status",
      "type": "text"
    }
  ],
  "departments": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "site_id",
      "type": "integer",
      "references": "sites.id"
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "employee_contracts": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "employee_id",
      "type": "integer",
      "references": "employees.id"
    },
    {
      "name": "start_date",
      "type": "date"
    },
    {
      "name": "end_date",
      "type": "date"
    }
  ],
  "employee_skills": [
    {
      "name": "id",
      "type": "integer"
    },
    {
      "name": "employee_id",
      "type": "integer",
      "primary": true,
      "references": "employees.id"
    },
    {
      "name": "skill_id",
      "type": "integer",
      "primary": true,
      "references": "skills.id"
    },
    {
      "name": "rating",
      "type": "integer"
    }
  ],
  "employees": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "job_title_id",
      "type": "integer",
      "references": "job_titles.id"
    },
    {
      "name": "name",
      "type": "text"
    },
    {
      "name": "salary",
      "type": "numeric(12,2)"
    }
  ],
  "expense_items": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "report_id",
      "type": "integer",
      "references": "expense_reports.id"
    },
    {
      "name": "account_id",
      "type": "integer",
      "references": "ledger_accounts.id"
    },
    {
      "name": "amount",
      "type": "numeric(12,2)"
    }
  ],
  "expense_reports": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "employee_id",
      "type": "integer",
      "references": "employees.id"
    },
    {
      "name": "event_date",
      "type": "date"
    },
    {
      "name": "status",
      "type": "text"
    }
  ],
  "goods_receipts": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "purchase_order_id",
      "type": "integer",
      "references": "purchase_orders.id"
    },
    {
      "name": "warehouse_id",
      "type": "integer",
      "references": "warehouses.id"
    },
    {
      "name": "event_date",
      "type": "date"
    }
  ],
  "inventory": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "product_id",
      "type": "integer",
      "references": "products.id"
    },
    {
      "name": "bin_id",
      "type": "integer",
      "references": "warehouse_bins.id"
    },
    {
      "name": "quantity",
      "type": "integer"
    }
  ],
  "invoice_lines": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "invoice_id",
      "type": "integer",
      "references": "invoices.id"
    },
    {
      "name": "product_id",
      "type": "integer",
      "references": "products.id"
    },
    {
      "name": "quantity",
      "type": "integer"
    },
    {
      "name": "price",
      "type": "numeric(12,2)"
    }
  ],
  "invoice_terms": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "name",
      "type": "text"
    },
    {
      "name": "days",
      "type": "integer"
    }
  ],
  "invoices": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "order_id",
      "type": "integer",
      "references": "orders.id"
    },
    {
      "name": "terms_id",
      "type": "integer",
      "references": "invoice_terms.id"
    },
    {
      "name": "event_date",
      "type": "date"
    },
    {
      "name": "amount",
      "type": "numeric(12,2)"
    },
    {
      "name": "status",
      "type": "text"
    }
  ],
  "job_titles": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "department_id",
      "type": "integer",
      "references": "departments.id"
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "journal_entries": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "employee_id",
      "type": "integer",
      "references": "employees.id"
    },
    {
      "name": "event_date",
      "type": "date"
    }
  ],
  "journal_lines": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "entry_id",
      "type": "integer",
      "references": "journal_entries.id"
    },
    {
      "name": "account_id",
      "type": "integer",
      "references": "ledger_accounts.id"
    },
    {
      "name": "amount",
      "type": "numeric(12,2)"
    }
  ],
  "leads": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "customer_id",
      "type": "integer",
      "references": "customers.id"
    },
    {
      "name": "campaign_id",
      "type": "integer",
      "references": "campaigns.id"
    },
    {
      "name": "event_date",
      "type": "date"
    },
    {
      "name": "status",
      "type": "text"
    }
  ],
  "leave_requests": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "employee_id",
      "type": "integer",
      "references": "employees.id"
    },
    {
      "name": "event_date",
      "type": "date"
    },
    {
      "name": "quantity",
      "type": "integer"
    }
  ],
  "ledger_accounts": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "opportunities": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "lead_id",
      "type": "integer",
      "references": "leads.id"
    },
    {
      "name": "employee_id",
      "type": "integer",
      "references": "employees.id"
    },
    {
      "name": "amount",
      "type": "numeric(12,2)"
    },
    {
      "name": "status",
      "type": "text"
    }
  ],
  "order_items": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "order_id",
      "type": "integer",
      "references": "orders.id"
    },
    {
      "name": "product_id",
      "type": "integer",
      "references": "products.id"
    },
    {
      "name": "quantity",
      "type": "integer"
    },
    {
      "name": "price",
      "type": "numeric(12,2)"
    }
  ],
  "orders": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "customer_id",
      "type": "integer",
      "references": "customers.id"
    },
    {
      "name": "channel_id",
      "type": "integer",
      "references": "sales_channels.id"
    },
    {
      "name": "employee_id",
      "type": "integer",
      "references": "employees.id"
    },
    {
      "name": "event_date",
      "type": "date"
    },
    {
      "name": "status",
      "type": "text"
    }
  ],
  "payment_methods": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "payments": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "invoice_id",
      "type": "integer",
      "references": "invoices.id"
    },
    {
      "name": "method_id",
      "type": "integer",
      "references": "payment_methods.id"
    },
    {
      "name": "event_date",
      "type": "date"
    },
    {
      "name": "amount",
      "type": "numeric(12,2)"
    }
  ],
  "product_categories": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "product_suppliers": [
    {
      "name": "id",
      "type": "integer"
    },
    {
      "name": "product_id",
      "type": "integer",
      "primary": true,
      "references": "products.id"
    },
    {
      "name": "supplier_id",
      "type": "integer",
      "primary": true,
      "references": "suppliers.id"
    },
    {
      "name": "price",
      "type": "numeric(12,2)"
    }
  ],
  "products": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "category_id",
      "type": "integer",
      "references": "product_categories.id"
    },
    {
      "name": "brand_id",
      "type": "integer",
      "references": "brands.id"
    },
    {
      "name": "name",
      "type": "text"
    },
    {
      "name": "price",
      "type": "numeric(12,2)"
    }
  ],
  "purchase_order_items": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "purchase_order_id",
      "type": "integer",
      "references": "purchase_orders.id"
    },
    {
      "name": "product_id",
      "type": "integer",
      "references": "products.id"
    },
    {
      "name": "quantity",
      "type": "integer"
    },
    {
      "name": "price",
      "type": "numeric(12,2)"
    }
  ],
  "purchase_orders": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "supplier_id",
      "type": "integer",
      "references": "suppliers.id"
    },
    {
      "name": "buyer_id",
      "type": "integer",
      "references": "employees.id"
    },
    {
      "name": "event_date",
      "type": "date"
    },
    {
      "name": "status",
      "type": "text"
    }
  ],
  "quote_items": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "quote_id",
      "type": "integer",
      "references": "quotes.id"
    },
    {
      "name": "product_id",
      "type": "integer",
      "references": "products.id"
    },
    {
      "name": "quantity",
      "type": "integer"
    },
    {
      "name": "price",
      "type": "numeric(12,2)"
    }
  ],
  "quotes": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "opportunity_id",
      "type": "integer",
      "references": "opportunities.id"
    },
    {
      "name": "event_date",
      "type": "date"
    }
  ],
  "receipt_items": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "receipt_id",
      "type": "integer",
      "references": "goods_receipts.id"
    },
    {
      "name": "product_id",
      "type": "integer",
      "references": "products.id"
    },
    {
      "name": "quantity",
      "type": "integer"
    }
  ],
  "regions": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "return_items": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "return_id",
      "type": "integer",
      "references": "returns.id"
    },
    {
      "name": "product_id",
      "type": "integer",
      "references": "products.id"
    },
    {
      "name": "quantity",
      "type": "integer"
    }
  ],
  "returns": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "order_id",
      "type": "integer",
      "references": "orders.id"
    },
    {
      "name": "event_date",
      "type": "date"
    },
    {
      "name": "status",
      "type": "text"
    }
  ],
  "sales_channels": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "satisfaction_surveys": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "ticket_id",
      "type": "integer",
      "references": "tickets.id"
    },
    {
      "name": "rating",
      "type": "integer"
    },
    {
      "name": "event_date",
      "type": "date"
    }
  ],
  "service_plans": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "name",
      "type": "text"
    },
    {
      "name": "price",
      "type": "numeric(12,2)"
    }
  ],
  "service_visits": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "subscription_id",
      "type": "integer",
      "references": "subscriptions.id"
    },
    {
      "name": "employee_id",
      "type": "integer",
      "references": "employees.id"
    },
    {
      "name": "event_date",
      "type": "date"
    }
  ],
  "shipment_events": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "shipment_id",
      "type": "integer",
      "references": "shipments.id"
    },
    {
      "name": "event_date",
      "type": "date"
    },
    {
      "name": "status",
      "type": "text"
    }
  ],
  "shipments": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "order_id",
      "type": "integer",
      "references": "orders.id"
    },
    {
      "name": "warehouse_id",
      "type": "integer",
      "references": "warehouses.id"
    },
    {
      "name": "carrier_id",
      "type": "integer",
      "references": "carriers.id"
    },
    {
      "name": "event_date",
      "type": "date"
    }
  ],
  "sites": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "country_id",
      "type": "integer",
      "references": "countries.id"
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "skills": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "stock_movements": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "inventory_id",
      "type": "integer",
      "references": "inventory.id"
    },
    {
      "name": "employee_id",
      "type": "integer",
      "references": "employees.id"
    },
    {
      "name": "quantity",
      "type": "integer"
    },
    {
      "name": "event_date",
      "type": "date"
    }
  ],
  "subscriptions": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "customer_id",
      "type": "integer",
      "references": "customers.id"
    },
    {
      "name": "plan_id",
      "type": "integer",
      "references": "service_plans.id"
    },
    {
      "name": "start_date",
      "type": "date"
    },
    {
      "name": "end_date",
      "type": "date"
    }
  ],
  "supplier_contacts": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "supplier_id",
      "type": "integer",
      "references": "suppliers.id"
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "suppliers": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "country_id",
      "type": "integer",
      "references": "countries.id"
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "support_queues": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "department_id",
      "type": "integer",
      "references": "departments.id"
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "territories": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "region_id",
      "type": "integer",
      "references": "regions.id"
    },
    {
      "name": "manager_id",
      "type": "integer",
      "references": "employees.id"
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "ticket_messages": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "ticket_id",
      "type": "integer",
      "references": "tickets.id"
    },
    {
      "name": "employee_id",
      "type": "integer",
      "references": "employees.id"
    },
    {
      "name": "event_date",
      "type": "date"
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "ticket_tag_links": [
    {
      "name": "id",
      "type": "integer"
    },
    {
      "name": "ticket_id",
      "type": "integer",
      "primary": true,
      "references": "tickets.id"
    },
    {
      "name": "tag_id",
      "type": "integer",
      "primary": true,
      "references": "ticket_tags.id"
    }
  ],
  "ticket_tags": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "tickets": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "customer_id",
      "type": "integer",
      "references": "customers.id"
    },
    {
      "name": "queue_id",
      "type": "integer",
      "references": "support_queues.id"
    },
    {
      "name": "assignee_id",
      "type": "integer",
      "references": "employees.id"
    },
    {
      "name": "event_date",
      "type": "date"
    },
    {
      "name": "status",
      "type": "text"
    },
    {
      "name": "priority",
      "type": "text"
    }
  ],
  "training_courses": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "skill_id",
      "type": "integer",
      "references": "skills.id"
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "training_enrollments": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "employee_id",
      "type": "integer",
      "references": "employees.id"
    },
    {
      "name": "course_id",
      "type": "integer",
      "references": "training_courses.id"
    },
    {
      "name": "event_date",
      "type": "date"
    }
  ],
  "warehouse_bins": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "warehouse_id",
      "type": "integer",
      "references": "warehouses.id"
    },
    {
      "name": "name",
      "type": "text"
    }
  ],
  "warehouses": [
    {
      "name": "id",
      "type": "integer",
      "primary": true
    },
    {
      "name": "site_id",
      "type": "integer",
      "references": "sites.id"
    },
    {
      "name": "manager_id",
      "type": "integer",
      "references": "employees.id"
    },
    {
      "name": "name",
      "type": "text"
    }
  ]
};

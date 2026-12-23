# Padokkhep — Single-Order Checkout Demo

A small, dependency-free checkout demo with a responsive Bengali storefront and a Python HTTP API. Orders and idempotency keys are stored together in SQLite so that retries return the original order instead of creating another one.

## Live Demo

🚀 **Try the application here:** 
[Padokkhep — Single-Order Checkout Demo](https://single-order-checkout-demo.onrender.com/)

## Run locally

Requirements: Python 3.10 or newer. From this directory, run:

```bash
python server.py
```

Open <http://127.0.0.1:8000> in your browser. The SQLite database is created as `orders.sqlite3` in this directory. Set `ORDER_DB` to use a different database path, or set `PORT` to change the listening port.

## How duplicate orders are prevented

1. The frontend validates the form, disables the submit button while a request is pending, and ignores further submits during that time.
2. On the first submit, the browser creates a UUID idempotency key and saves it with the request payload in `sessionStorage`. Retries reuse both the key and the original payload. The saved entry is removed after a successful response.
3. The API requires the key. SQLite enforces `UNIQUE(idempotency_key)`, and the insert runs inside a `BEGIN IMMEDIATE` transaction. Concurrent requests using the same key cannot create multiple rows.
4. A request with the same key and same validated payload returns the existing order (`200`, `replayed: true`). Reusing the key with a different payload returns `409 Conflict`.
5. The backend validates the product, quantity, name, phone number, and address. It calculates the price itself rather than trusting a price sent by the browser.

## API

### `POST /api/orders`

Required header: `Idempotency-Key: <UUID>`

Example JSON body:

```json
{
  "productId": "classic-runner",
  "quantity": 1,
  "customerName": "A customer",
  "phone": "01700000000",
  "address": "House 1, Road 2, Dhaka"
}
```

Responses: `201 Created` for a new order, `200 OK` when an existing order is replayed, `409 Conflict` when a key is reused with different data, and `422 Unprocessable Entity` for invalid input.

### Other endpoints

- `GET /api/orders/<id>` — retrieve an order by ID.
- `GET /api/health` — check whether the API is responding.

## Deployment note

The app reads the deployment platform's `PORT` environment variable and listens on `0.0.0.0`, so it can run as a web service. Free hosting plans may use ephemeral filesystems; if so, the SQLite database can be lost on restart, redeploy, or sleep. Use persistent storage or a managed database if order data must survive those events.

## Scope and production considerations

The product catalogue and price are fixed for this demo, and no payment provider is integrated. A production checkout should bind checkout intents to an authenticated customer or cart, coordinate inventory reservation, use the payment provider's idempotency mechanism, and add appropriate rate limiting, logging, origin/CSRF protections, and database migrations.

If browser storage is cleared, a new browser session can create a new key and the backend will treat it as a new checkout intent. A real application should issue a stable checkout-intent or order token tied to the customer/cart so that intent remains identifiable across sessions.

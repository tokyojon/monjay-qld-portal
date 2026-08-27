import sqlite3
import os

DB_NAME = "orders.db"

def get_connection(db_path=DB_NAME):
    """Establishes connection to the SQLite database and enables foreign keys."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

def init_db(db_path=DB_NAME):
    """Initializes database tables if they do not exist."""
    conn = get_connection(db_path)
    cursor = conn.cursor()
    
    # 1. Create packing_slips table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS packing_slips (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        file_name TEXT NOT NULL,
        file_path TEXT NOT NULL,
        uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """)
    
    # 2. Create orders table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        packing_slip_id INTEGER,
        order_number TEXT NOT NULL,
        customer_name TEXT NOT NULL,
        order_date TEXT,
        status TEXT DEFAULT 'Pending',
        FOREIGN KEY (packing_slip_id) REFERENCES packing_slips(id) ON DELETE CASCADE
    );
    """)
    
    # 3. Create order_line_items table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS order_line_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER NOT NULL,
        item_code TEXT NOT NULL,
        description TEXT NOT NULL,
        quantity_ordered INTEGER NOT NULL,
        FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE
    );
    """)
    
    # 4. Create picking_tickets table (With Signature and Recipient Email)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS picking_tickets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER NOT NULL,
        picked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        notes TEXT,
        signature_base64 TEXT,
        recipient_email TEXT DEFAULT 'jonny6@hotmail.com',
        FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE
    );
    """)
    
    # Check if signature_base64 column exists (in case database was created prior)
    cursor.execute("PRAGMA table_info(picking_tickets);")
    columns = [col[1] for col in cursor.fetchall()]
    if "signature_base64" not in columns:
        cursor.execute("ALTER TABLE picking_tickets ADD COLUMN signature_base64 TEXT;")
    if "recipient_email" not in columns:
        cursor.execute("ALTER TABLE picking_tickets ADD COLUMN recipient_email TEXT DEFAULT 'jonny6@hotmail.com';")
    
    # 5. Create picking_ticket_items table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS picking_ticket_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        picking_ticket_id INTEGER NOT NULL,
        line_item_id INTEGER NOT NULL,
        is_picked INTEGER NOT NULL CHECK (is_picked IN (0, 1)),
        comment TEXT,
        FOREIGN KEY (picking_ticket_id) REFERENCES picking_tickets(id) ON DELETE CASCADE,
        FOREIGN KEY (line_item_id) REFERENCES order_line_items(id) ON DELETE CASCADE
    );
    """)
    
    # 6. Create inventory table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS inventory (
        item_code TEXT PRIMARY KEY,
        description TEXT NOT NULL,
        quantity_in_stock INTEGER DEFAULT 0
    );
    """)
    
    # 7. Create sales_orders table (Incoming Stock)
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS sales_orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_number TEXT NOT NULL,
        customer_name TEXT NOT NULL,
        order_date TEXT,
        file_name TEXT,
        file_path TEXT,
        status TEXT DEFAULT 'Pending'
    );
    """)
    
    # 8. Create sales_order_items table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS sales_order_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sales_order_id INTEGER NOT NULL,
        item_code TEXT NOT NULL,
        description TEXT NOT NULL,
        quantity_ordered INTEGER NOT NULL,
        quantity_received INTEGER DEFAULT 0,
        FOREIGN KEY (sales_order_id) REFERENCES sales_orders(id) ON DELETE CASCADE
    );
    """)
    
    # Seed inventory with default items if empty
    cursor.execute("SELECT COUNT(*) as cnt FROM inventory")
    row = cursor.fetchone()
    if row["cnt"] == 0:
        default_items = [
            ("MJ-GARLIC-250", "Monjay Garlic Dip 250g", 20),
            ("MJ-HUMMUS-250", "Monjay Hummus Classic 250g", 30),
            ("MJ-TZATZ-250", "Monjay Tzatziki 250g", 15),
            ("MJ-BABAG-250", "Monjay Babaganoush Eggplant 250g", 10)
        ]
        cursor.executemany(
            "INSERT INTO inventory (item_code, description, quantity_in_stock) VALUES (?, ?, ?)",
            default_items
        )
        
    conn.commit()
    conn.close()

# --- PACKING SLIP & ORDER CRUD ---

def save_packing_slip_and_order(file_name, file_path, order_number, customer_name, order_date, line_items, db_path=DB_NAME):
    conn = get_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO packing_slips (file_name, file_path) VALUES (?, ?)",
            (file_name, file_path)
        )
        packing_slip_id = cursor.lastrowid
        
        cursor.execute(
            "INSERT INTO orders (packing_slip_id, order_number, customer_name, order_date, status) VALUES (?, ?, ?, ?, 'Pending')",
            (packing_slip_id, order_number, customer_name, order_date)
        )
        order_id = cursor.lastrowid
        
        for item in line_items:
            cursor.execute(
                "INSERT INTO order_line_items (order_id, item_code, description, quantity_ordered) VALUES (?, ?, ?, ?)",
                (order_id, item.get("item_code", ""), item.get("description", ""), item.get("quantity_ordered", 0))
            )
        conn.commit()
        return order_id
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

def get_orders_list(db_path=DB_NAME):
    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT o.id, o.order_number, o.customer_name, o.order_date, o.status, ps.file_name, ps.file_path, o.packing_slip_id
        FROM orders o
        LEFT JOIN packing_slips ps ON o.packing_slip_id = ps.id
        ORDER BY o.id DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_order_by_id(order_id, db_path=DB_NAME):
    conn = get_connection(db_path)
    cursor = conn.cursor()
    
    cursor.execute("""
        SELECT o.id, o.order_number, o.customer_name, o.order_date, o.status, o.packing_slip_id, ps.file_name, ps.file_path
        FROM orders o
        LEFT JOIN packing_slips ps ON o.packing_slip_id = ps.id
        WHERE o.id = ?
    """, (order_id,))
    order_row = cursor.fetchone()
    
    if not order_row:
        conn.close()
        return None
        
    cursor.execute("""
        SELECT id, item_code, description, quantity_ordered
        FROM order_line_items
        WHERE order_id = ?
    """, (order_id,))
    item_rows = cursor.fetchall()
    
    order_dict = dict(order_row)
    order_dict["line_items"] = [dict(i) for i in item_rows]
    conn.close()
    return order_dict

def update_order_details(order_id, order_number, customer_name, order_date, line_items, db_path=DB_NAME):
    conn = get_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE orders
            SET order_number = ?, customer_name = ?, order_date = ?
            WHERE id = ?
        """, (order_number, customer_name, order_date, order_id))
        
        cursor.execute("SELECT id FROM order_line_items WHERE order_id = ?", (order_id,))
        existing_ids = {row["id"] for row in cursor.fetchall()}
        processed_ids = set()
        
        for item in line_items:
            item_id = item.get("id")
            if item_id and item_id in existing_ids:
                cursor.execute("""
                    UPDATE order_line_items
                    SET item_code = ?, description = ?, quantity_ordered = ?
                    WHERE id = ?
                """, (item.get("item_code"), item.get("description"), item.get("quantity_ordered"), item_id))
                processed_ids.add(item_id)
            else:
                cursor.execute("""
                    INSERT INTO order_line_items (order_id, item_code, description, quantity_ordered)
                    VALUES (?, ?, ?, ?)
                """, (order_id, item.get("item_code"), item.get("description"), item.get("quantity_ordered")))
                processed_ids.add(cursor.lastrowid)
                
        ids_to_delete = existing_ids - processed_ids
        for del_id in ids_to_delete:
            cursor.execute("DELETE FROM order_line_items WHERE id = ?", (del_id,))
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

def delete_order_and_slip(order_id, db_path=DB_NAME):
    conn = get_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT ps.id, ps.file_path
            FROM orders o
            JOIN packing_slips ps ON o.packing_slip_id = ps.id
            WHERE o.id = ?
        """, (order_id,))
        row = cursor.fetchone()
        file_path = None
        if row:
            slip_id = row["id"]
            file_path = row["file_path"]
            cursor.execute("DELETE FROM packing_slips WHERE id = ?", (slip_id,))
        else:
            cursor.execute("DELETE FROM orders WHERE id = ?", (order_id,))
        conn.commit()
        return file_path
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

# --- OUTBOUND PICKING & INVENTORY DEDUCTION ---

def save_picking_ticket(order_id, item_states, notes="", signature_base64=None, recipient_email="jonny6@hotmail.com", db_path=DB_NAME):
    """
    Saves the picking ticket, ticket line items, updates order status, and
    subtracts the picked quantities from the inventory.
    """
    conn = get_connection(db_path)
    try:
        cursor = conn.cursor()
        
        # Insert picking ticket (Include signature and email)
        cursor.execute(
            "INSERT INTO picking_tickets (order_id, notes, signature_base64, recipient_email) VALUES (?, ?, ?, ?)",
            (order_id, notes, signature_base64, recipient_email)
        )
        ticket_id = cursor.lastrowid
        
        for item in item_states:
            # 1. Insert picking ticket item
            cursor.execute("""
                INSERT INTO picking_ticket_items (picking_ticket_id, line_item_id, is_picked, comment)
                VALUES (?, ?, ?, ?)
            """, (ticket_id, item["line_item_id"], item["is_picked"], item.get("comment", "")))
            
            # 2. Subtract from inventory ONLY if item was picked (is_picked == 1)
            if item["is_picked"] == 1:
                cursor.execute("""
                    SELECT item_code, quantity_ordered 
                    FROM order_line_items 
                    WHERE id = ?
                """, (item["line_item_id"],))
                li_row = cursor.fetchone()
                if li_row:
                    item_code = li_row["item_code"]
                    qty_ordered = li_row["quantity_ordered"]
                    
                    # Update inventory stock - clamp at 0 minimum
                    cursor.execute("""
                        UPDATE inventory 
                        SET quantity_in_stock = MAX(0, quantity_in_stock - ?)
                        WHERE item_code = ?
                    """, (qty_ordered, item_code))
        
        # Update order status to Picked
        cursor.execute("UPDATE orders SET status = 'Picked' WHERE id = ?", (order_id,))
        conn.commit()
        return ticket_id
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

def get_picking_tickets_list(db_path=DB_NAME):
    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT pt.id, pt.order_id, pt.picked_at, pt.notes, o.order_number, o.customer_name, pt.recipient_email
        FROM picking_tickets pt
        JOIN orders o ON pt.order_id = o.id
        ORDER BY pt.picked_at DESC
    """)
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_picking_ticket_details(ticket_id, db_path=DB_NAME):
    conn = get_connection(db_path)
    cursor = conn.cursor()
    
    cursor.execute("""
        SELECT pt.id, pt.order_id, pt.picked_at, pt.notes, pt.signature_base64, pt.recipient_email,
               o.order_number, o.customer_name, o.order_date
        FROM picking_tickets pt
        JOIN orders o ON pt.order_id = o.id
        WHERE pt.id = ?
    """, (ticket_id,))
    header_row = cursor.fetchone()
    
    if not header_row:
        conn.close()
        return None
        
    cursor.execute("""
        SELECT pti.id, pti.line_item_id, pti.is_picked, pti.comment, 
               oli.item_code, oli.description, oli.quantity_ordered
        FROM picking_ticket_items pti
        JOIN order_line_items oli ON pti.line_item_id = oli.id
        WHERE pti.picking_ticket_id = ?
    """, (ticket_id,))
    item_rows = cursor.fetchall()
    
    ticket_dict = dict(header_row)
    ticket_dict["items"] = [dict(i) for i in item_rows]
    conn.close()
    return ticket_dict

# --- INVENTORY CRUD ---

def get_inventory(db_path=DB_NAME):
    """Retrieves all inventory stock levels."""
    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT item_code, description, quantity_in_stock FROM inventory ORDER BY item_code ASC")
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def update_inventory_stock(item_code, quantity, db_path=DB_NAME):
    """Updates the inventory stock to an absolute level."""
    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE inventory 
        SET quantity_in_stock = ? 
        WHERE item_code = ?
    """, (quantity, item_code))
    conn.commit()
    conn.close()

# --- INCOMING SALES ORDERS & STOCK RECEIVING ---

def save_sales_order(order_number, customer_name, order_date, file_name, file_path, line_items, db_path=DB_NAME):
    """Saves a Sales Order and its items in a transaction."""
    conn = get_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO sales_orders (order_number, customer_name, order_date, file_name, file_path, status)
            VALUES (?, ?, ?, ?, ?, 'Pending')
        """, (order_number, customer_name, order_date, file_name, file_path))
        so_id = cursor.lastrowid
        
        for item in line_items:
            cursor.execute("""
                INSERT INTO sales_order_items (sales_order_id, item_code, description, quantity_ordered, quantity_received)
                VALUES (?, ?, ?, ?, 0)
            """, (so_id, item.get("item_code", ""), item.get("description", ""), item.get("quantity_ordered", 0)))
            
        conn.commit()
        return so_id
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

def get_sales_orders_list(db_path=DB_NAME):
    """Gets list of all sales orders."""
    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT id, order_number, customer_name, order_date, file_name, file_path, status FROM sales_orders ORDER BY id DESC")
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_sales_order_by_id(so_id, db_path=DB_NAME):
    """Retrieves full details of a sales order."""
    conn = get_connection(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT id, order_number, customer_name, order_date, file_name, file_path, status FROM sales_orders WHERE id = ?", (so_id,))
    so_row = cursor.fetchone()
    
    if not so_row:
        conn.close()
        return None
        
    cursor.execute("SELECT id, item_code, description, quantity_ordered, quantity_received FROM sales_order_items WHERE sales_order_id = ?", (so_id,))
    item_rows = cursor.fetchall()
    
    so_dict = dict(so_row)
    so_dict["line_items"] = [dict(i) for i in item_rows]
    conn.close()
    return so_dict

def receive_sales_order(so_id, item_receipts, db_path=DB_NAME):
    """
    Receives stock from a sales order, records the received quantities,
    and adds the received quantities directly to the inventory.
    item_receipts is list of dict: [{"line_item_id": int, "quantity_received": int}]
    """
    conn = get_connection(db_path)
    try:
        cursor = conn.cursor()
        
        for item in item_receipts:
            # 1. Update received quantity in sales_order_items
            cursor.execute("""
                UPDATE sales_order_items
                SET quantity_received = ?
                WHERE id = ?
            """, (item["quantity_received"], item["line_item_id"]))
            
            # 2. Get item info to add to inventory
            cursor.execute("""
                SELECT item_code, description 
                FROM sales_order_items 
                WHERE id = ?
            """, (item["line_item_id"],))
            so_item = cursor.fetchone()
            
            if so_item:
                item_code = so_item["item_code"]
                desc = so_item["description"]
                qty_rec = item["quantity_received"]
                
                # 3. Add to inventory (upsert pattern)
                cursor.execute("""
                    INSERT INTO inventory (item_code, description, quantity_in_stock)
                    VALUES (?, ?, ?)
                    ON CONFLICT(item_code) DO UPDATE SET
                        quantity_in_stock = quantity_in_stock + excluded.quantity_in_stock
                """, (item_code, desc, qty_rec))
                
        # 4. Set sales order status to Received
        cursor.execute("UPDATE sales_orders SET status = 'Received' WHERE id = ?", (so_id,))
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

def delete_sales_order(so_id, db_path=DB_NAME):
    """Deletes a sales order and returns the file path of its image."""
    conn = get_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT file_path FROM sales_orders WHERE id = ?", (so_id,))
        row = cursor.fetchone()
        file_path = row["file_path"] if row else None
        
        cursor.execute("DELETE FROM sales_orders WHERE id = ?", (so_id,))
        conn.commit()
        return file_path
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

import streamlit as st
import os
import shutil
import threading
import json
from datetime import datetime
import pandas as pd
from PIL import Image
from http.server import BaseHTTPRequestHandler, HTTPServer

import database
import extractor
import email_sender
import google_maps_utils

# --- BACKGROUND SIGNATURE SERVER ---

class SignatureHandler(BaseHTTPRequestHandler):
    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()
        
    def do_POST(self):
        content_length = int(self.headers['Content-Length'])
        post_data = self.rfile.read(content_length).decode('utf-8')
        
        # Save signature data to file
        os.makedirs("uploads", exist_ok=True)
        with open("uploads/signature_latest.txt", "w") as f:
            f.write(post_data)
            
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(b'{"status": "success"}')
        
    def log_message(self, format, *args):
        # Mute logging to avoid polluting stdout
        return

def run_sig_server():
    try:
        # Binds to 0.0.0.0 so tablets and mobile phones on the same network can POST signatures
        server = HTTPServer(('0.0.0.0', 8509), SignatureHandler)
        server.serve_forever()
    except Exception as e:
        print(f"Signature server thread exception: {e}")

# Start the signature server thread if not already running in the current Streamlit process
if "sig_server_started" not in st.session_state:
    thread = threading.Thread(target=run_sig_server, daemon=True)
    thread.start()
    st.session_state["sig_server_started"] = True

# --- INITIALIZATION ---

database.init_db()
os.makedirs("uploads", exist_ok=True)

# Set page configuration
st.set_page_config(
    page_title="Monjay QLD Inventory & Delivery Portal",
    page_icon="🚚",
    layout="wide",
)

st.title("🚚 Monjay QLD: Inventory & Route Optimization Portal")
st.markdown("---")

# API Keys Check in Sidebar
api_key_gemini = os.getenv("GEMINI_API_KEY")
api_key_maps = os.getenv("GOOGLE_MAPS_API_KEY")

st.sidebar.subheader("🔌 Connection Status")
if not api_key_gemini:
    st.sidebar.warning("⚠️ **GEMINI_API_KEY** not set (using mock fallback).")
else:
    st.sidebar.success("🔑 Gemini AI API Connected")

if not api_key_maps:
    st.sidebar.warning("⚠️ **GOOGLE_MAPS_API_KEY** not set (using mock mapping).")
else:
    st.sidebar.success("🗺️ Google Maps API Connected")

# Sidebar navigation
page = st.sidebar.radio(
    "Navigation",
    ["Inventory Status", "Receive Stock (Sales Order)", "Scan Packing Slip", "Picking & Dispatch", "Delivery Optimizer", "Picking History"]
)

# Check for signature updates from the background server
sig_file = "uploads/signature_latest.txt"
if os.path.exists(sig_file):
    try:
        with open(sig_file, "r") as f:
            sig_data = f.read().strip()
        if sig_data:
            st.session_state["signature_base64"] = sig_data
            os.remove(sig_file)
            st.rerun()
    except Exception as e:
        pass

# ----------------- PAGE 1: INVENTORY STATUS -----------------
if page == "Inventory Status":
    st.header("🗄️ Real-time Stock Inventory")
    st.markdown("Monitor current warehouse stock levels. Stock is automatically added when receiving Sales Orders, and subtracted when Packing Slips are signed by customers.")
    
    inventory = database.get_inventory()
    
    if not inventory:
        st.info("No items in inventory.")
    else:
        inv_df = pd.DataFrame(inventory)
        inv_df = inv_df.rename(columns={
            "item_code": "Item Code / SKU",
            "description": "Description",
            "quantity_in_stock": "In Stock Qty"
        })
        
        # Display inventory
        col_inv1, col_inv2 = st.columns([2, 1])
        with col_inv1:
            st.dataframe(inv_df, use_container_width=True, hide_index=True)
            
        with col_inv2:
            st.subheader("Manual Stock Adjustment")
            adj_item = st.selectbox("Select Item to Adjust", options=[item["item_code"] for item in inventory])
            adj_qty = st.number_input("New Stock Quantity", min_value=0, value=next(i["quantity_in_stock"] for i in inventory if i["item_code"] == adj_item), step=1)
            
            if st.button("Update Stock Level", type="secondary"):
                database.update_inventory_stock(adj_item, adj_qty)
                st.success(f"Updated {adj_item} stock to {adj_qty}.")
                st.rerun()

# ----------------- PAGE 2: RECEIVE STOCK (SALES ORDER) -----------------
elif page == "Receive Stock (Sales Order)":
    st.header("📥 Receive Stock (Sales Order / PO)")
    st.markdown("Upload or photograph a Sales Order to receive incoming stock and add it to your inventory.")
    
    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Upload Document")
        uploaded_file = st.file_uploader("Upload Sales Order Image (JPEG)", type=["jpg", "jpeg"])
    with col2:
        st.subheader("Camera Capture")
        captured_file = st.camera_input("Take photo of Sales Order")
        
    selected_image = captured_file if captured_file is not None else uploaded_file
    
    if selected_image is not None:
        st.success("📷 Sales Order Image acquired!")
        image = Image.open(selected_image)
        st.image(image, caption="Sales Order Doc", width=400)
        
        if st.button("🚀 Extract & Check In Incoming Stock", type="primary"):
            with st.spinner("Extracting items from Sales Order..."):
                # Save temp file
                temp_filename = f"temp_so_{int(datetime.now().timestamp())}.jpg"
                temp_path = os.path.join("uploads", temp_filename)
                image.save(temp_path)
                
                # Extract
                result = extractor.extract_packing_slip_details(temp_path)
                
                if result["success"]:
                    st.session_state["so_extracted_data"] = result["data"]
                    st.session_state["so_temp_file_path"] = temp_path
                    st.session_state["so_temp_file_name"] = temp_filename
                    st.success(f"Extracted details using {result['source']}!")
                else:
                    st.error(f"Extraction failed: {result.get('error')}")
                    if os.path.exists(temp_path):
                        os.remove(temp_path)
                        
    # Display checklist to check-in stock
    if "so_extracted_data" in st.session_state:
        st.markdown("---")
        st.subheader("📥 Verify Received Stock Qty")
        st.markdown("Review the items from the Sales Order. Adjust the **Quantity Received** box to match what was actually delivered to the warehouse, then click **Add Stock**.")
        
        so_data = st.session_state["so_extracted_data"]
        
        col_m1, col_m2 = st.columns(2)
        with col_m1:
            so_number = st.text_input("Sales Order / PO Number", value=so_data.get("order_number", ""))
        with col_m2:
            supplier_name = st.text_input("Supplier / Customer Name", value=so_data.get("customer_name", ""))
            
        items = so_data.get("line_items", [])
        
        # Build check-in table
        st.write("### Items Received Checklist")
        
        # Grid header
        col_h1, col_h2, col_h3, col_h4 = st.columns([2, 4, 2, 2])
        with col_h1:
            st.markdown("**Item Code / SKU**")
        with col_h2:
            st.markdown("**Description**")
        with col_h3:
            st.markdown("**Ordered Qty**")
        with col_h4:
            st.markdown("**Quantity Received**")
        st.markdown("<hr style='margin: 5px 0 15px 0;'>", unsafe_allow_html=True)
        
        received_items_states = []
        for idx, item in enumerate(items):
            col_b1, col_b2, col_b3, col_b4 = st.columns([2, 4, 2, 2])
            with col_b1:
                st.markdown(f"`{item['item_code']}`")
            with col_b2:
                st.markdown(item['description'])
            with col_b3:
                st.markdown(str(item['quantity_ordered']))
            with col_b4:
                # Default quantity received is equal to ordered quantity
                qty_rec = st.number_input(
                    "Qty Received", 
                    min_value=0, 
                    value=item.get("quantity_ordered", 0), 
                    step=1, 
                    key=f"so_rec_{idx}",
                    label_visibility="collapsed"
                )
                
            received_items_states.append({
                "item_code": item["item_code"],
                "description": item["description"],
                "quantity_ordered": item.get("quantity_ordered", 0),
                "quantity_received": qty_rec
            })
            st.markdown("<hr style='margin: 5px 0 5px 0; border-top: 1px dashed #eee;'>", unsafe_allow_html=True)
            
        col_btn1, col_btn2 = st.columns([1, 5])
        with col_btn1:
            if st.button("➕ Add Stock to Inventory", type="primary"):
                try:
                    # 1. Save Sales Order
                    so_id = database.save_sales_order(
                        order_number=so_number,
                        customer_name=supplier_name,
                        order_date=datetime.now().strftime("%Y-%m-%d"),
                        file_name=st.session_state["so_temp_file_name"],
                        file_path=st.session_state["so_temp_file_path"],
                        line_items=received_items_states
                    )
                    
                    # 2. Receive and add to inventory
                    so_details = database.get_sales_order_by_id(so_id)
                    receipt_states = []
                    for idx, r_item in enumerate(so_details["line_items"]):
                        receipt_states.append({
                            "line_item_id": r_item["id"],
                            "quantity_received": received_items_states[idx]["quantity_received"]
                        })
                    database.receive_sales_order(so_id, receipt_states)
                    
                    st.success("🎉 Stock successfully added to Inventory! Sales Order logged.")
                    del st.session_state["so_extracted_data"]
                    del st.session_state["so_temp_file_path"]
                    del st.session_state["so_temp_file_name"]
                    st.rerun()
                except Exception as ex:
                    st.error(f"Error checking in stock: {ex}")
        with col_btn2:
            if st.button("Cancel"):
                if os.path.exists(st.session_state["so_temp_file_path"]):
                    os.remove(st.session_state["so_temp_file_path"])
                del st.session_state["so_extracted_data"]
                del st.session_state["so_temp_file_path"]
                del st.session_state["so_temp_file_name"]
                st.info("Stock receive cancelled.")
                st.rerun()

# ----------------- PAGE 3: SCAN PACKING SLIP -----------------
elif page == "Scan Packing Slip":
    st.header("📄 Upload Outbound Packing Slip")
    st.markdown("Record a new packing slip/order from a photo or upload.")
    
    col1, col2 = st.columns(2)
    with col1:
        st.subheader("File Upload")
        uploaded_file = st.file_uploader("Upload Packing Slip Image", type=["jpg", "jpeg"])
    with col2:
        st.subheader("Camera Scan")
        captured_file = st.camera_input("Take photo of packing slip")
        
    selected_image = captured_file if captured_file is not None else uploaded_file
    
    if selected_image is not None:
        st.success("📷 Packing slip image acquired!")
        image = Image.open(selected_image)
        st.image(image, caption="Packing Slip", width=400)
        
        if st.button("🚀 Run AI Extraction", type="primary"):
            with st.spinner("Extracting packing slip..."):
                temp_filename = f"temp_ps_{int(datetime.now().timestamp())}.jpg"
                temp_path = os.path.join("uploads", temp_filename)
                image.save(temp_path)
                
                result = extractor.extract_packing_slip_details(temp_path)
                if result["success"]:
                    st.session_state["extracted_data"] = result["data"]
                    st.session_state["temp_file_path"] = temp_path
                    st.session_state["temp_file_name"] = temp_filename
                    st.success("Data extracted successfully!")
                else:
                    st.error(f"Failed extraction: {result.get('error')}")
                    if os.path.exists(temp_path):
                        os.remove(temp_path)
                        
    if "extracted_data" in st.session_state:
        st.markdown("---")
        st.subheader("Verify Packing Slip Details")
        ext_data = st.session_state["extracted_data"]
        
        col_meta1, col_meta2, col_meta3 = st.columns(3)
        with col_meta1:
            order_number = st.text_input("Order Number", value=ext_data.get("order_number", ""))
        with col_meta2:
            customer_name = st.text_input("Customer Name", value=ext_data.get("customer_name", ""))
        with col_meta3:
            order_date = st.text_input("Order Date (YYYY-MM-DD)", value=ext_data.get("order_date", ""))
            
        items_df = pd.DataFrame(ext_data.get("line_items", []))
        if items_df.empty:
            items_df = pd.DataFrame(columns=["item_code", "description", "quantity_ordered"])
        items_df = items_df.reindex(columns=["item_code", "description", "quantity_ordered"])
        
        edited_items_df = st.data_editor(
            items_df,
            column_config={
                "item_code": st.column_config.TextColumn("Item Code/SKU", required=True),
                "description": st.column_config.TextColumn("Description", required=True),
                "quantity_ordered": st.column_config.NumberColumn("Qty Ordered", min_value=1, step=1, required=True),
            },
            num_rows="dynamic",
            use_container_width=True
        )
        
        col_act1, col_act2 = st.columns([1, 5])
        with col_act1:
            if st.button("Save Outbound Order", type="primary"):
                try:
                    database.save_packing_slip_and_order(
                        file_name=st.session_state["temp_file_name"],
                        file_path=st.session_state["temp_file_path"],
                        order_number=order_number,
                        customer_name=customer_name,
                        order_date=order_date,
                        line_items=edited_items_df.to_dict(orient="records")
                    )
                    st.success("Packing slip saved! Ready for picking checklist.")
                    del st.session_state["extracted_data"]
                    del st.session_state["temp_file_path"]
                    del st.session_state["temp_file_name"]
                    st.rerun()
                except Exception as ex:
                    st.error(f"Error: {ex}")
        with col_act2:
            if st.button("Cancel Order"):
                if os.path.exists(st.session_state["temp_file_path"]):
                    os.remove(st.session_state["temp_file_path"])
                del st.session_state["extracted_data"]
                del st.session_state["temp_file_path"]
                del st.session_state["temp_file_name"]
                st.rerun()

# ----------------- PAGE 4: PICKING & DISPATCH -----------------
elif page == "Picking & Dispatch":
    st.header("✍️ Sign-off & Dispatch Packing Slip")
    st.markdown("Generate customer check-offs and sign-offs for outgoing deliveries. Signature will automatically be emailed to **jonny6@hotmail.com** and stock subtracted from inventory.")
    
    orders = database.get_orders_list()
    pending_orders = [o for o in orders if o["status"] == "Pending"]
    
    if not pending_orders:
        st.info("All outbound orders have been picked/delivered.")
    else:
        selected_order_id = st.selectbox(
            "Select Order to Dispatch",
            options=[o["id"] for o in pending_orders],
            format_func=lambda oid: f"Order {next(o['order_number'] for o in pending_orders if o['id'] == oid)} - {next(o['customer_name'] for o in pending_orders if o['id'] == oid)}"
        )
        
        if selected_order_id:
            order = database.get_order_by_id(selected_order_id)
            
            if order:
                st.markdown("---")
                col_d1, col_d2, col_d3 = st.columns(3)
                with col_d1:
                    st.markdown(f"**Order / PO Number:** {order['order_number']}")
                with col_d2:
                    st.markdown(f"**Consignee Name:** {order['customer_name']}")
                with col_d3:
                    st.markdown(f"**Order Date:** {order['order_date']}")
                    
                st.markdown("### 📋 Consignee Verification Checklist")
                st.markdown("Have the receiver check off each item on delivery. Add notes at the end of the line if there are short-deliveries or damages.")
                
                # Header row
                col1, col2, col3, col4, col5 = st.columns([1, 2, 4, 1.5, 4])
                with col1:
                    st.markdown("**Received?**")
                with col2:
                    st.markdown("**Item Code**")
                with col3:
                    st.markdown("**Description**")
                with col4:
                    st.markdown("**Ordered Qty**")
                with col5:
                    st.markdown("**Comment / Discrepancy Note**")
                st.markdown("<hr style='margin: 5px 0 15px 0;'>", unsafe_allow_html=True)
                
                item_states = []
                for item in order["line_items"]:
                    col_p1, col_p2, col_p3, col_p4, col_p5 = st.columns([1, 2, 4, 1.5, 4])
                    with col_p1:
                        is_picked = st.checkbox("", key=f"ds_chk_{item['id']}", value=True)
                    with col_p2:
                        st.markdown(f"`{item['item_code']}`")
                    with col_p3:
                        st.markdown(item["description"])
                    with col_p4:
                        st.markdown(f"**{item['quantity_ordered']}**")
                    with col_p5:
                        comment = st.text_input(
                            "Discrepancy Note",
                            key=f"ds_comm_{item['id']}",
                            label_visibility="collapsed",
                            placeholder="Ok / Damaged / Shortage..."
                        )
                    item_states.append({
                        "line_item_id": item["id"],
                        "is_picked": 1 if is_picked else 0,
                        "comment": comment
                    })
                    st.markdown("<hr style='margin: 5px 0 5px 0; border-top: 1px dashed #eee;'>", unsafe_allow_html=True)
                
                st.subheader("✍️ Customer Signature Pad")
                st.markdown("Please have the customer draw their signature inside the box below and click **Done & Save**.")
                
                # Render touch-responsive signature pad iframe
                signature_pad_html = """
                <div style="border: 2px solid #ccc; border-radius: 5px; padding: 10px; background: white; text-align: center; font-family: sans-serif;">
                    <canvas id="sig-canvas" width="450" height="150" style="border: 1px solid #999; cursor: crosshair; touch-action: none; background: #fafafa; border-radius: 4px;"></canvas>
                    <br/>
                    <button id="sig-clearBtn" style="margin: 8px; padding: 6px 12px; font-weight: bold; background-color: #f0f0f0; border: 1px solid #ccc; border-radius: 4px; cursor: pointer;">Clear Pad</button>
                    <button id="sig-submitBtn" style="margin: 8px; padding: 6px 16px; font-weight: bold; background-color: #28a745; color: white; border: none; border-radius: 4px; cursor: pointer;">Done & Save</button>
                    <p id="sig-status" style="color: #666; font-size: 13px; margin: 5px 0 0 0;">Draw signature inside the gray box.</p>
                </div>
                <script>
                    var canvas = document.getElementById("sig-canvas");
                    var ctx = canvas.getContext("2d");
                    ctx.strokeStyle = "#111";
                    ctx.lineWidth = 3;
                    var drawing = false;
                    var mousePos = { x:0, y:0 };
                    var lastPos = mousePos;

                    canvas.addEventListener("mousedown", function(e) {
                        drawing = true;
                        lastPos = getMousePos(canvas, e);
                    }, false);
                    canvas.addEventListener("mouseup", function(e) { drawing = false; }, false);
                    canvas.addEventListener("mousemove", function(e) { mousePos = getMousePos(canvas, e); }, false);

                    // Touch events for tablet and mobile
                    canvas.addEventListener("touchstart", function(e) {
                        mousePos = getTouchPos(canvas, e);
                        var touch = e.touches[0];
                        var mouseEvent = new MouseEvent("mousedown", {
                            clientX: touch.clientX,
                            clientY: touch.clientY
                        });
                        canvas.dispatchEvent(mouseEvent);
                    }, false);
                    canvas.addEventListener("touchend", function(e) {
                        var mouseEvent = new MouseEvent("mouseup", {});
                        canvas.dispatchEvent(mouseEvent);
                    }, false);
                    canvas.addEventListener("touchmove", function(e) {
                        var touch = e.touches[0];
                        var mouseEvent = new MouseEvent("mousemove", {
                            clientX: touch.clientX,
                            clientY: touch.clientY
                        });
                        canvas.dispatchEvent(mouseEvent);
                    }, false);

                    // Prevent scrolling when drawing on touch screens
                    document.body.addEventListener("touchstart", function(e) {
                        if (e.target == canvas) { e.preventDefault(); }
                    }, { passive: false });
                    document.body.addEventListener("touchend", function(e) {
                        if (e.target == canvas) { e.preventDefault(); }
                    }, { passive: false });
                    document.body.addEventListener("touchmove", function(e) {
                        if (e.target == canvas) { e.preventDefault(); }
                    }, { passive: false });

                    function getMousePos(canvasDom, mouseEvent) {
                        var rect = canvasDom.getBoundingClientRect();
                        return {
                            x: mouseEvent.clientX - rect.left,
                            y: mouseEvent.clientY - rect.top
                        };
                    }
                    function getTouchPos(canvasDom, touchEvent) {
                        var rect = canvasDom.getBoundingClientRect();
                        return {
                            x: touchEvent.touches[0].clientX - rect.left,
                            y: touchEvent.touches[0].clientY - rect.top
                        };
                    }
                    window.requestAnimFrame = (function(callback) {
                        return window.requestAnimationFrame || 
                               window.webkitRequestAnimationFrame ||
                               window.mozRequestAnimationFrame ||
                               window.oRequestAnimationFrame ||
                               window.msRequestAnimationFrame ||
                               function(callback) { window.setTimeout(callback, 1000/60); };
                    })();
                    function renderCanvas() {
                        if (drawing) {
                            ctx.beginPath();
                            ctx.moveTo(lastPos.x, lastPos.y);
                            ctx.lineTo(mousePos.x, mousePos.y);
                            ctx.stroke();
                            lastPos = mousePos;
                        }
                    }
                    (function drawLoop() {
                        requestAnimFrame(drawLoop);
                        renderCanvas();
                    })();

                    // Clear button
                    document.getElementById("sig-clearBtn").addEventListener("click", function(e) {
                        ctx.clearRect(0, 0, canvas.width, canvas.height);
                        document.getElementById("sig-status").innerHTML = "Pad cleared. Draw again.";
                    }, false);

                    // Submit button
                    document.getElementById("sig-submitBtn").addEventListener("click", function(e) {
                        var dataUrl = canvas.toDataURL("image/png");
                        document.getElementById("sig-status").innerHTML = "Saving signature...";
                        
                        var url = 'http://' + window.location.hostname + ':8509/signature';
                        fetch(url, {
                            method: 'POST',
                            body: dataUrl,
                            headers: { 'Content-Type': 'text/plain' }
                        })
                        .then(response => response.json())
                        .then(data => {
                            document.getElementById("sig-status").innerHTML = "✅ Signature saved successfully!";
                        })
                        .catch(err => {
                            console.error(err);
                            document.getElementById("sig-status").innerHTML = "⚠️ Saving failed. Check connection.";
                        });
                    }, false);
                </script>
                """
                st.components.v1.html(signature_pad_html, height=230)
                
                # Check if signature was captured
                sig_captured = "signature_base64" in st.session_state
                if sig_captured:
                    st.success("✍️ Signature loaded!")
                    st.image(st.session_state["signature_base64"], width=200, caption="Preview of captured signature")
                    if st.button("Reset Signature Preview"):
                        del st.session_state["signature_base64"]
                        st.rerun()
                else:
                    st.warning("⚠️ Signature required. Draw above and click 'Done & Save' first.")
                
                st.markdown("<br>", unsafe_allow_html=True)
                st.subheader("General Dispatch Comments")
                general_notes = st.text_area("Add delivery comments / notes for the packing slip")
                
                email_input = st.text_input("Send PDF/Receipt Copy to Email", value="jonny6@hotmail.com")
                
                if st.button("💾 Finalize & Dispatch Order", type="primary", disabled=not sig_captured):
                    try:
                        # 1. Save picking ticket and update order status (triggers inventory deduction)
                        ticket_id = database.save_picking_ticket(
                            order_id=selected_order_id,
                            item_states=item_states,
                            notes=general_notes,
                            signature_base64=st.session_state["signature_base64"],
                            recipient_email=email_input
                        )
                        
                        # 2. Trigger Email Send
                        ticket_details = database.get_picking_ticket_details(ticket_id)
                        email_res = email_sender.send_signed_packing_slip(order, ticket_details, to_email=email_input)
                        
                        st.success(f"🎉 Packing Slip delivery recorded. Stock subtracted from inventory.")
                        
                        if email_res["sent"]:
                            st.success(f"📧 Delivery receipt sent to **{email_input}** successfully!")
                        else:
                            st.info(f"📧 Email test mode: preview file saved at [{os.path.basename(email_res['file_path'])}](file:///{os.path.abspath(email_res['file_path'])}).")
                            
                        # Clear signature from session
                        del st.session_state["signature_base64"]
                        st.balloons()
                        st.rerun()
                    except Exception as ex:
                        st.error(f"Error finalizing delivery: {ex}")

# ----------------- PAGE 5: DELIVERY OPTIMIZER -----------------
elif page == "Delivery Optimizer":
    st.header("🗺️ Delivery Address & Route Optimizer")
    st.markdown("Select multiple orders to check customer hours of operation, delivery instructions, and construct the most direct, toll-free optimized route.")
    
    orders = database.get_orders_list()
    pending_orders = [o for o in orders if o["status"] == "Pending"]
    
    if not pending_orders:
        st.info("No pending orders available to optimize routing.")
    else:
        st.subheader("Select Orders to Route")
        # Multi-select
        selected_orders_ids = st.multiselect(
            "Orders to Include in Route Plan",
            options=[o["id"] for o in pending_orders],
            format_func=lambda oid: f"Order {next(o['order_number'] for o in pending_orders if o['id'] == oid)} - {next(o['customer_name'] for o in pending_orders if o['id'] == oid)}"
        )
        
        if selected_orders_ids:
            st.write(f"Routing {len(selected_orders_ids)} orders.")
            
            # Start/End Warehouse Location (Brisbane City Centre default)
            st.subheader("Starting Point / Depo")
            depo_address = st.text_input("Depo Address", value="Queen St, Brisbane City QLD 4000")
            
            if st.button("🚀 Calculate Optimized Route", type="primary"):
                with st.spinner("Geocoding addresses and optimizing route..."):
                    # 1. Geocode Depo
                    depo_place = google_maps_utils.get_place_details("Monjay QLD Depo", depo_address, api_key_maps)
                    origin_lat = depo_place["lat"]
                    origin_lng = depo_place["lng"]
                    
                    # 2. Geocode WPs and fetch details (Opening Hours & Instructions)
                    waypoints = []
                    customer_details = []
                    
                    for oid in selected_orders_ids:
                        order = database.get_order_by_id(oid)
                        customer_name = order["customer_name"]
                        
                        # Fetch places details
                        place = google_maps_utils.get_place_details(customer_name, "", api_key_maps)
                        
                        waypoints.append({
                            "lat": place["lat"],
                            "lng": place["lng"],
                            "name": customer_name
                        })
                        
                        customer_details.append({
                            "order_number": order["order_number"],
                            "name": customer_name,
                            "address": place["address"],
                            "opening_hours": place["opening_hours"],
                            "instructions": place["instructions"]
                        })
                        
                    # 3. Calculate route
                    route_res = google_maps_utils.get_optimized_route(origin_lat, origin_lng, waypoints, api_key_maps)
                    
                    if route_res["success"]:
                        st.success("Route optimization completed successfully!")
                        
                        # Distance & duration
                        dist_km = route_res["distance_meters"] / 1000.0
                        dur_mins = float(route_res["duration_str"].replace("s", "")) / 60.0
                        
                        col_r1, col_r2 = st.columns(2)
                        with col_r1:
                            st.metric("Total Route Distance", f"{dist_km:.2f} km")
                        with col_r2:
                            st.metric("Estimated Travel Time", f"{dur_mins:.1f} minutes")
                            
                        # Show map
                        path_coords = route_res["path_coordinates"]
                        if path_coords:
                            # Convert coordinates to dataframe
                            map_df = pd.DataFrame(path_coords, columns=["lat", "lon"])
                            st.subheader("Route Visualizer Map")
                            st.map(map_df, use_container_width=True)
                            
                        # Display optimized itinerary
                        st.subheader("🗺️ Optimized Delivery Itinerary (Tolls Avoided)")
                        st.markdown("Waypoints have been reordered by the Routes API to find the most direct path with minimal corners.")
                        
                        # Display order list details
                        st.markdown("### Stop-by-Stop Itinerary Details")
                        
                        st.markdown(f"🚩 **Depo (Start):** {depo_place['address']}")
                        st.markdown("<hr style='margin: 5px 0 5px 0;'>", unsafe_allow_html=True)
                        
                        # Reordered stops list
                        for idx, wp in enumerate(route_res["ordered_waypoints"]):
                            # Match waypoint name to customer details
                            det = next(d for d in customer_details if d["name"] == wp["name"])
                            
                            st.markdown(f"🚚 **Stop {idx+1}: {det['name']}** (Order #{det['order_number']})")
                            st.markdown(f"📍 **Address:** {det['address']}")
                            
                            # Opening hours list
                            with st.expander("🕒 Times of Operation"):
                                for h_line in det["opening_hours"]:
                                    st.write(f"- {h_line}")
                                    
                            st.markdown(f"ℹ️ **Delivery / Access Instructions:** {det['instructions']}")
                            st.markdown("<hr style='margin: 5px 0 5px 0;'>", unsafe_allow_html=True)
                            
                        st.markdown(f"🏁 **Depo (Finish):** {depo_place['address']}")
                        
                        # Google Maps attribution
                        st.markdown("<p style='font-size:11px; color:#666;'>Google Maps</p>", unsafe_allow_html=True)
                    else:
                        st.error("Failed to compute optimized route.")

# ----------------- PAGE 6: PICKING HISTORY -----------------
elif page == "Picking History":
    st.header("📜 Dispatch History Log")
    st.markdown("Inspect previous deliveries, comments, and customer signatures.")
    
    tickets = database.get_picking_tickets_list()
    
    if not tickets:
        st.info("No dispatched orders recorded.")
    else:
        tickets_df = pd.DataFrame(tickets)
        tickets_df = tickets_df.rename(columns={
            "id": "Ticket ID",
            "order_number": "Order / PO Number",
            "customer_name": "Customer Name",
            "picked_at": "Dispatched At",
            "recipient_email": "Emailed To",
            "notes": "Comments"
        })
        
        st.dataframe(
            tickets_df[["Ticket ID", "Order / PO Number", "Customer Name", "Dispatched At", "Emailed To"]],
            use_container_width=True,
            hide_index=True
        )
        
        st.markdown("---")
        st.subheader("🔍 Delivery Receipt Inspection")
        
        selected_ticket_id = st.selectbox(
            "Select ticket to view receipt details",
            options=[t["id"] for t in tickets],
            format_func=lambda tid: f"Ticket #{tid} - Order {next(t['order_number'] for t in tickets if t['id'] == tid)} ({next(t['customer_name'] for t in tickets if t['id'] == tid)})"
        )
        
        if selected_ticket_id:
            ticket = database.get_picking_ticket_details(selected_ticket_id)
            if ticket:
                col_i1, col_i2 = st.columns(2)
                with col_i1:
                    st.markdown(f"**Ticket ID:** #{ticket['id']}")
                    st.markdown(f"**Customer:** {ticket['customer_name']}")
                    st.markdown(f"**Dispatched At:** {ticket['picked_at']}")
                    st.markdown(f"**Emailed To:** {ticket['recipient_email']}")
                with col_i2:
                    st.markdown(f"**Order Number:** {ticket['order_number']}")
                    st.markdown(f"**Order Date:** {ticket['order_date']}")
                    st.markdown(f"**Comments:** {ticket['notes'] if ticket['notes'] else '*None*'}")
                    
                st.markdown("### Delivered Items")
                rep_items = []
                for item in ticket["items"]:
                    rep_items.append({
                        "Item Code": item["item_code"],
                        "Description": item["description"],
                        "Ordered Qty": item["quantity_ordered"],
                        "Delivered?": "✅ Yes" if item["is_picked"] == 1 else "❌ No",
                        "Comment": item["comment"]
                    })
                st.table(pd.DataFrame(rep_items))
                
                # Display signature
                if ticket.get("signature_base64"):
                    st.markdown("### Customer Signature")
                    st.image(ticket["signature_base64"], width=250, caption="Recorded Signature")

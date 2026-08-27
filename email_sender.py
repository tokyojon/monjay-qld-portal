import os
import base64
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.image import MIMEImage
from datetime import datetime
from dotenv import load_dotenv

# Load environment variables
load_dotenv()
load_dotenv(os.path.expanduser("~/.env"))

# Ensure sent_emails folder exists for local previews
os.makedirs("sent_emails", exist_ok=True)

def generate_email_html(order, ticket, embed_sig_as_data_uri=False):
    """
    Generates the HTML email body for a signed packing slip.
    If embed_sig_as_data_uri is True, it embeds the signature image directly in the HTML
    using a data URI (ideal for web previewing).
    Otherwise, it uses a 'cid:signature_image' placeholder (ideal for real email delivery).
    """
    order_number = order["order_number"]
    customer_name = order["customer_name"]
    order_date = order["order_date"]
    picked_at = ticket["picked_at"]
    general_notes = ticket["notes"]
    
    # Table rows
    table_rows = ""
    for item in ticket["items"]:
        status_icon = "✅ Yes" if item["is_picked"] == 1 else "❌ No"
        status_color = "#d4edda" if item["is_picked"] == 1 else "#f8d7da"
        status_text_color = "#155724" if item["is_picked"] == 1 else "#721c24"
        
        table_rows += f"""
        <tr style="border-bottom: 1px solid #ddd;">
            <td style="padding: 10px; font-family: monospace;">{item['item_code']}</td>
            <td style="padding: 10px;">{item['description']}</td>
            <td style="padding: 10px; text-align: center;">{item['quantity_ordered']}</td>
            <td style="padding: 10px; text-align: center; background-color: {status_color}; color: {status_text_color}; font-weight: bold; border-radius: 4px;">{status_icon}</td>
            <td style="padding: 10px; color: #555; font-style: italic;">{item['comment'] if item['comment'] else '&mdash;'}</td>
        </tr>
        """
        
    signature_src = ""
    if ticket.get("signature_base64"):
        if embed_sig_as_data_uri:
            signature_src = ticket["signature_base64"]
        else:
            signature_src = "cid:signature_image"
            
    signature_html = ""
    if signature_src:
        signature_html = f"""
        <div style="margin-top: 30px; border-top: 2px solid #333; padding-top: 15px; max-width: 300px;">
            <p style="margin: 0 0 10px 0; font-size: 14px; font-weight: bold; color: #555;">Customer Signature:</p>
            <img src="{signature_src}" alt="Customer Signature" style="max-height: 100px; border: 1px solid #ddd; background: #fafafa; border-radius: 4px;"/>
        </div>
        """
        
    html_body = f"""
    <html>
    <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333; background-color: #f9f9f9; padding: 20px;">
        <div style="max-width: 700px; margin: 0 auto; background: white; padding: 30px; border-radius: 8px; border: 1px solid #eee; box-shadow: 0 4px 6px rgba(0,0,0,0.05);">
            <!-- Header -->
            <div style="border-bottom: 3px solid #007bff; padding-bottom: 15px; margin-bottom: 20px;">
                <h2 style="margin: 0 0 5px 0; color: #007bff;">DELIVERY RECEIPT & PACKING SLIP</h2>
                <p style="margin: 0; color: #666; font-size: 14px;">Monjay QLD Distribution</p>
            </div>
            
            <!-- Metadata -->
            <table style="width: 100%; margin-bottom: 25px; font-size: 15px;">
                <tr>
                    <td style="padding: 5px 0;"><strong>Order / PO Number:</strong> {order_number}</td>
                    <td style="padding: 5px 0; text-align: right;"><strong>Date:</strong> {order_date}</td>
                </tr>
                <tr>
                    <td style="padding: 5px 0;"><strong>Customer Name:</strong> {customer_name}</td>
                    <td style="padding: 5px 0; text-align: right;"><strong>Delivered At:</strong> {picked_at}</td>
                </tr>
            </table>
            
            <!-- Table -->
            <table style="width: 100%; border-collapse: collapse; margin-bottom: 25px; font-size: 14px;">
                <thead>
                    <tr style="background-color: #f2f2f2; border-bottom: 2px solid #ddd;">
                        <th style="padding: 12px 10px; text-align: left;">Item Code</th>
                        <th style="padding: 12px 10px; text-align: left;">Description</th>
                        <th style="padding: 12px 10px; text-align: center; width: 80px;">Ordered</th>
                        <th style="padding: 12px 10px; text-align: center; width: 100px;">Delivered</th>
                        <th style="padding: 12px 10px; text-align: left;">Discrepancy Notes</th>
                    </tr>
                </thead>
                <tbody>
                    {table_rows}
                </tbody>
            </table>
            
            <!-- General Notes -->
            <div style="background-color: #f8f9fa; border-left: 4px solid #17a2b8; padding: 15px; margin-bottom: 25px; border-radius: 4px;">
                <p style="margin: 0 0 5px 0; font-weight: bold; color: #17a2b8;">Delivery / General Comments:</p>
                <p style="margin: 0; font-style: italic; color: #555;">{general_notes if general_notes else '*No comments provided*'}</p>
            </div>
            
            <!-- Signature -->
            {signature_html}
            
            <!-- Footer -->
            <div style="margin-top: 40px; border-top: 1px solid #eee; padding-top: 15px; font-size: 11px; color: #999; text-align: center;">
                This receipt was automatically generated and sent to {ticket['recipient_email']} upon customer confirmation.
            </div>
        </div>
    </body>
    </html>
    """
    return html_body

def send_signed_packing_slip(order, ticket, to_email="jonny6@hotmail.com"):
    """
    Sends the signed packing slip HTML email.
    If SMTP variables are not configured in the env, it saves a local HTML file
    containing the signature in data URI format and returns a dict with status details.
    """
    # 1. Update ticket dict with recipient email for tracking
    ticket["recipient_email"] = to_email
    
    # 2. Get SMTP details
    smtp_server = os.getenv("SMTP_SERVER")
    smtp_port = os.getenv("SMTP_PORT")
    smtp_user = os.getenv("SMTP_USER")
    smtp_pass = os.getenv("SMTP_PASSWORD")
    from_email = os.getenv("SMTP_FROM", "no-reply@monjayqld.com.au")
    
    is_smtp_valid = smtp_server and smtp_port and smtp_user and smtp_pass
    
    if not is_smtp_valid:
        # Save a local HTML preview file with inline base64 signature
        preview_html = generate_email_html(order, ticket, embed_sig_as_data_uri=True)
        timestamp = int(datetime.now().timestamp())
        preview_filename = f"sent_emails/email_{order['order_number']}_{timestamp}.html"
        
        with open(preview_filename, "w", encoding="utf-8") as f:
            f.write(preview_html)
            
        print(f"SMTP details missing. Saved email preview to {preview_filename}")
        return {
            "sent": False,
            "saved_local": True,
            "file_path": preview_filename,
            "recipient": to_email,
            "message": "Saved locally as preview (SMTP credentials not configured)."
        }
        
    try:
        # Create message
        msg = MIMEMultipart("related")
        msg["Subject"] = f"Delivery Receipt - Order {order['order_number']} - {order['customer_name']}"
        msg["From"] = from_email
        msg["To"] = to_email
        
        # Build HTML content
        html_content = generate_email_html(order, ticket, embed_sig_as_data_uri=False)
        
        # Record HTML part
        msg_alternative = MIMEMultipart("alternative")
        msg.attach(msg_alternative)
        msg_html = MIMEText(html_content, "html")
        msg_alternative.attach(msg_html)
        
        # Attach signature image if present
        sig_data_b64 = ticket.get("signature_base64")
        if sig_data_b64 and "base64," in sig_data_b64:
            try:
                # Remove header "data:image/png;base64,"
                raw_b64 = sig_data_b64.split("base64,")[1]
                sig_bytes = base64.b64decode(raw_b64)
                
                # Create image attachment
                msg_image = MIMEImage(sig_bytes, name="signature.png")
                msg_image.add_header("Content-ID", "<signature_image>")
                msg_image.add_header("Content-Disposition", "inline", filename="signature.png")
                msg.attach(msg_image)
            except Exception as e:
                print(f"Failed to attach signature image: {e}")
                
        # Send SMTP mail
        port = int(smtp_port)
        if port == 465:
            server = smtplib.SMTP_SSL(smtp_server, port)
        else:
            server = smtplib.SMTP(smtp_server, port)
            if port == 587:
                server.starttls()
                
        server.login(smtp_user, smtp_pass)
        server.sendmail(from_email, [to_email], msg.as_string())
        server.quit()
        
        return {
            "sent": True,
            "saved_local": False,
            "recipient": to_email,
            "message": f"Successfully emailed to {to_email}."
        }
    except Exception as e:
        print(f"SMTP error sending email: {e}")
        # Save a backup preview local file in case of SMTP failure
        preview_html = generate_email_html(order, ticket, embed_sig_as_data_uri=True)
        timestamp = int(datetime.now().timestamp())
        preview_filename = f"sent_emails/failed_email_{order['order_number']}_{timestamp}.html"
        with open(preview_filename, "w", encoding="utf-8") as f:
            f.write(preview_html)
            
        return {
            "sent": False,
            "saved_local": True,
            "file_path": preview_filename,
            "recipient": to_email,
            "error": str(e),
            "message": f"SMTP Error: {e}. Saved backup preview locally."
        }

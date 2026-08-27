import os
import json
from google import genai
from google.genai import types
from pydantic import BaseModel, Field
from PIL import Image
from dotenv import load_dotenv

# Load env variables from project root or home directory
load_dotenv()
load_dotenv(os.path.expanduser("~/.env"))

class OrderLineItem(BaseModel):
    item_code: str = Field(description="The code, SKU, product number, or item reference code of the item.")
    description: str = Field(description="The text description or name of the item.")
    quantity_ordered: int = Field(description="The quantity ordered or delivered as an integer.")

class PackingSlipData(BaseModel):
    order_number: str = Field(description="The invoice number, purchase order (PO) number, or packing slip number.")
    customer_name: str = Field(description="The name of the customer, delivery address name, or client company.")
    order_date: str = Field(description="The date the order or packing slip was issued, formatted as YYYY-MM-DD.")
    line_items: list[OrderLineItem] = Field(description="The list of line items on the packing slip.")

def extract_packing_slip_details(image_path: str) -> dict:
    """
    Loads the JPEG packing slip image and uses Gemini to extract structured info.
    If GEMINI_API_KEY is missing, returns mock data for demo/testing purposes.
    """
    # Fetch from env
    api_key = os.getenv("GEMINI_API_KEY")
    
    if not api_key:
        print("GEMINI_API_KEY not found in environment. Using mock data fallback.")
        return get_mock_data()
        
    try:
        # Initialize client with API key
        client = genai.Client(api_key=api_key)
        
        # Load image using PIL
        img = Image.open(image_path)
        
        prompt = """
        Analyze this packing slip image. Extract:
        1. The order number (or purchase order / invoice number).
        2. The customer or delivery recipient's name.
        3. The date of the packing slip (format as YYYY-MM-DD).
        4. All individual line items including their item codes/SKUs, descriptions, and quantities.
        
        If any field is completely illegible or missing, use an empty string.
        """
        
        # Call Gemini 2.5 Flash
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=[img, prompt],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=PackingSlipData,
                temperature=0.1
            )
        )
        
        # Parse JSON output
        data = json.loads(response.text)
        return {
            "success": True,
            "data": data,
            "source": "Gemini AI"
        }
    except Exception as e:
        print(f"Error calling Gemini API: {e}")
        return {
            "success": False,
            "error": str(e),
            "data": get_mock_data()["data"],
            "source": "Mock Data (Fallback due to API error)"
        }

def get_mock_data() -> dict:
    """Returns realistic mock data for testing/demo when API key is missing."""
    return {
        "success": True,
        "source": "Mock Data (No API Key)",
        "data": {
            "order_number": "PO-1004523",
            "customer_name": "Antigravity Foods QLD",
            "order_date": "2026-08-28",
            "line_items": [
                {"item_code": "MJ-GARLIC-250", "description": "Monjay Garlic Dip 250g", "quantity_ordered": 12},
                {"item_code": "MJ-HUMMUS-250", "description": "Monjay Hummus Classic 250g", "quantity_ordered": 24},
                {"item_code": "MJ-TZATZ-250", "description": "Monjay Tzatziki 250g", "quantity_ordered": 12},
                {"item_code": "MJ-BABAG-250", "description": "Monjay Babaganoush Eggplant 250g", "quantity_ordered": 6}
            ]
        }
    }

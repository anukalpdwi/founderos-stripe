"""
Token-Oriented Object Notation (TOON) Utility
Converts Python structured objects (lists of dicts, flat dicts) into an highly 
token-efficient string representation for LLM prompt injections.
"""

from typing import Any

def to_toon(data: Any, root_name: str = "data") -> str:
    """
    Converts data to TOON format.
    Tabular format for lists of dictionaries, simple key-value for nested dicts.
    """
    if not data:
        return f"{root_name}: (empty)"
        
    if isinstance(data, list):
        # If it's not a list of dictionaries, just fallback to simple list display
        if not all(isinstance(item, dict) for item in data):
            return f"{root_name}[{len(data)}]:\n" + "\n".join(f"  - {i}" for i in data)
            
        # Discover all unique keys across all objects to form the schema header
        all_keys = []
        for item in data:
            for k in item.keys():
                if k not in all_keys:
                    all_keys.append(k)
                    
        if not all_keys:
            return f"{root_name}[{len(data)}]: (empty dicts)"
            
        # Build the TOON header: name[count]{field1, field2}:
        header = f"{root_name}[{len(data)}]{{{', '.join(all_keys)}}}:"
        
        # Build rows
        rows = []
        for item in data:
            row_vals = []
            for k in all_keys:
                raw_val = item.get(k, "")
                # Format string values safely: remove internal newlines and replace commas with semicolons
                if isinstance(raw_val, str):
                    safe_val = raw_val.replace("\n", " ").replace(",", ";")
                elif isinstance(raw_val, (dict, list)):
                    # For nested deep objects within rows, flatten them to minimal strings
                    import json
                    safe_val = json.dumps(raw_val).replace("\n", "").replace(",", ";")
                else:
                    safe_val = str(raw_val)
                    
                row_vals.append(safe_val)
                
            rows.append("  " + ", ".join(row_vals))
            
        return header + "\n" + "\n".join(rows)

    elif isinstance(data, dict):
        # Dictionary formatting
        lines = [f"{root_name}{{"]
        for k, v in data.items():
            if isinstance(v, (dict, list)):
                import json
                flat = json.dumps(v, separators=(',', ':'))
                lines.append(f"  {k}: {flat}")
            else:
                lines.append(f"  {k}: {v}")
        lines.append("}")
        return "\n".join(lines)
        
    else:
        return f"{root_name}: {str(data)}"

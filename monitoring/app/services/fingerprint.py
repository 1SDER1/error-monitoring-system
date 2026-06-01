import re
import hashlib

def normalize_stacktrace(stacktrace: str) -> str:
    # Удаление шестнадцатеричных адресов
    normalized = re.sub(r'0x[a-fA-F0-9]+', '<HEX>', stacktrace)
    
    # Удаление UUID
    normalized = re.sub(r'[a-fA-F0-9]{8}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{12}', '<UUID>', normalized)
    
    # Удаление длинных цепочек цифр (например, ID и т.д.)
    normalized = re.sub(r'\b\d{5,}\b', '<ID>', normalized)
    
    return normalized

def calculate_fingerprint(stacktrace: str) -> str:
    normalized = normalize_stacktrace(stacktrace)
    
    normalized_for_hash = re.sub(r'\s+', '', normalized)
    
    return hashlib.sha256(normalized_for_hash.encode('utf-8')).hexdigest()

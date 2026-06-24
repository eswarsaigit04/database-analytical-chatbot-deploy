import os
import sys
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

def main():
    # 1. Database connection parameters
    default_uri = "mysql://avnadmin:AVNS_N0Rm1OBHUFHdwMnpv7m@mysql-227feac6-eswarsainandan04-12ab.j.aivencloud.com:10586/defaultdb?ssl-mode=REQUIRED"
    connection_uri = os.environ.get("DATABASE_URL", default_uri)
    if len(sys.argv) > 1:
        connection_uri = sys.argv[1]
        
    print(f"[*] Raw connection URI: {connection_uri}")
    
    # Adapt URI for mysql-connector-python dialect
    if connection_uri.startswith("mysql://"):
        connection_uri = connection_uri.replace("mysql://", "mysql+mysqlconnector://", 1)
        
    # Strip query parameters that mysqlconnector doesn't support
    cleaned_uri = connection_uri
    if "?ssl-mode=" in cleaned_uri:
        cleaned_uri = cleaned_uri.split("?ssl-mode=")[0]
    elif "&ssl-mode=" in cleaned_uri:
        cleaned_uri = cleaned_uri.split("&ssl-mode=")[0]
    
    print(f"[*] Prepared connection URI: {cleaned_uri}")
    
    # 2. Establish database engine and execute DDL to drop columns
    try:
        engine = create_engine(cleaned_uri, connect_args={"connect_timeout": 10})
        
        with engine.connect() as conn:
            print("[+] Connection established successfully!")
            
            table_name = 'hybrid_manufacturing'
            columns_to_drop = ['Scheduled_Start', 'Scheduled_End']
            
            print(f"[*] Dropping columns {columns_to_drop} from '{table_name}'...")
            
            # ALTER TABLE to drop multiple columns in MySQL
            drop_columns_sql = f"ALTER TABLE {table_name} DROP COLUMN {columns_to_drop[0]}, DROP COLUMN {columns_to_drop[1]};"
            conn.execute(text(drop_columns_sql))
            conn.commit()
            
            print(f"[+] Columns {columns_to_drop} dropped successfully.")
            
    except OperationalError as e:
        print("\n" + "="*80)
        print("[!] DATABASE CONNECTION ERROR:")
        print(f"    {e}")
        print("="*80)
        sys.exit(1)
    except Exception as e:
        print(f"[!] Query execution failed: {e}")
        sys.exit(1)
        
    print("[+] Done!")

if __name__ == '__main__':
    main()

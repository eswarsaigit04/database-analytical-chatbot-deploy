import os
import sys
import re
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

def main():
    # 1. Locate the dataset
    script_dir = os.path.dirname(os.path.abspath(__file__))
    csv_path = os.path.join(script_dir, 'AI4I_2020_Predictive_Maintenance_Dataset.csv')
    
    print(f"[*] Checking for dataset file at: {csv_path}")
    if not os.path.exists(csv_path):
        print(f"[!] Error: Dataset file not found at {csv_path}")
        sys.exit(1)
        
    print("[*] Reading dataset...")
    try:
        df = pd.read_csv(csv_path)
        print(f"[+] Loaded {len(df)} rows and {len(df.columns)} columns from CSV.")
    except Exception as e:
        print(f"[!] Error reading CSV file: {e}")
        sys.exit(1)

    # 2. Sanitize column names for SQL compatibility (spaces to underscores, remove brackets)
    print("[*] Sanitizing column names...")
    cleaned_cols = []
    for col in df.columns:
        # Replace spaces and slashes with underscores, remove brackets and other special chars
        c = col.strip()
        c = c.replace(' ', '_')
        c = c.replace('[', '').replace(']', '')
        c = c.replace('(', '').replace(')', '')
        c = c.replace('/', '_')
        # Remove any non-alphanumeric chars except underscores
        c = re.sub(r'[^\w]', '', c)
        cleaned_cols.append(c)
    
    df.columns = cleaned_cols
    print(f"[+] Cleaned column names: {', '.join(df.columns[:5])} ...")

    # 3. Database connection parameters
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
    
    # 4. Establish database engine and verify connection
    try:
        engine = create_engine(cleaned_uri, connect_args={"connect_timeout": 10})
        
        # Test connection and create table
        with engine.connect() as conn:
            print("[+] Connection established successfully!")
            
            # Dynamically determine table name from CSV filename
            base_name = os.path.splitext(os.path.basename(csv_path))[0]
            table_name = base_name.lower().replace(' ', '_').replace('-', '_')
            
            print(f"[*] Dropping old '{table_name}' table if it exists...")
            conn.execute(text(f"DROP TABLE IF EXISTS {table_name}"))
            conn.commit()
            
            # Dynamically map Pandas data types to MySQL types
            mysql_cols = []
            for col_name, dtype in zip(df.columns, df.dtypes):
                if pd.api.types.is_integer_dtype(dtype):
                    mysql_cols.append(f"`{col_name}` BIGINT")
                elif pd.api.types.is_float_dtype(dtype):
                    mysql_cols.append(f"`{col_name}` DOUBLE")
                else:
                    mysql_cols.append(f"`{col_name}` VARCHAR(255)")
            
            # Create DDL with an explicit primary key to satisfy 'sql_require_primary_key' constraint
            create_table_ddl = f"""
            CREATE TABLE {table_name} (
                id INT AUTO_INCREMENT PRIMARY KEY,
                {', '.join(mysql_cols)}
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
            """
            
            print(f"[*] Creating table '{table_name}' with explicit primary key and dynamic schema...")
            conn.execute(text(create_table_ddl))
            conn.commit()
            print("[+] Table created successfully.")
            
    except OperationalError as e:
        print("\n" + "="*80)
        print("[!] DATABASE CONNECTION ERROR:")
        print(f"    {e}")
        print("="*80)
        sys.exit(1)
    except Exception as e:
        print(f"[!] Connection or table creation failed: {e}")
        sys.exit(1)

    # 5. Push data to MySQL server (appending to the newly created table)
    print(f"[*] Pushing data to '{table_name}' table...")
    try:
        df.to_sql(
            name=table_name,
            con=engine,
            if_exists='append',
            index=False,
            method='multi', # Multi-row insert for efficiency
            chunksize=500
        )
        print("[+] Data pushed successfully!")
        
        # Verify count
        with engine.connect() as conn:
            new_count = conn.execute(text(f"SELECT COUNT(*) FROM {table_name}")).scalar()
            print(f"[+] Verified row count in '{table_name}': {new_count}")
            
    except Exception as e:
        print(f"[!] Error inserting data into table: {e}")
        sys.exit(1)
        
    print("[+] Done!")

if __name__ == '__main__':
    main()

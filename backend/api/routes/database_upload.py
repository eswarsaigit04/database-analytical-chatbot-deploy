"""
api/routes/database_upload.py
==============================
Handles CSV / Excel file uploads — stores data as tables inside a dedicated
PostgreSQL schema on the app's own managed database (DATABASE_URL).

Schema naming:  upl_{org_slug}_{db_slug}   (max 63 chars, safe for PG)
Tables:         one table per CSV file / one table per Excel sheet

Registered on db_blueprint via init_upload_routes().
"""

import json
import os
import re
import shutil
import threading
import traceback
from urllib.parse import urlparse, parse_qs

import pandas as pd
from flask import request, jsonify, g, current_app
from sqlalchemy import create_engine, text

from utils.logger import logger
from auth.routes import require_auth
from pipeline.connection_manager import register_db as cm_register_db
from pipeline.metadata_pipeline import MetadataPipeline
from pipeline.local_extractor import sanitize_table_name


def _process_upload_background(
    db_id: str,
    org_id: str,
    user_id: str,
    display_name: str,
    database_name: str,
    safe_db_name: str,
    schema_name: str,
    storage_dir: str,
    ds_host: str,
    ds_port: int,
    ds_dbname: str,
    ds_user: str,
    ds_pass: str,
    ssl_mode: bool,
    is_testing: bool
) -> None:
    """Performs schema profiling, DDL generation, schema/table creation, and data loading in a background thread."""
    engine = None
    try:
        from pipeline.db_registry import DBRegistry
        from sqlalchemy import create_engine, text
        import shutil
        
        db_registry = DBRegistry()
        db_url_raw = os.getenv("DATABASE_URL", "")
        engine = create_engine(db_url_raw)

        # ── Step 3: Profile each file ────────────────────────────────────────
        saved_files = []
        schemas     = []

        # List all files in the temp directory that were synchronously saved
        uploaded_filenames = [f for f in os.listdir(storage_dir) if os.path.isfile(os.path.join(storage_dir, f))]

        for filename in uploaded_filenames:
            filepath = os.path.join(storage_dir, filename)
            ext       = os.path.splitext(filename)[1].lower()
            base_name = sanitize_table_name(os.path.splitext(filename)[0])

            if ext == ".csv":
                df = _read_csv(filepath)
                if df is not None and not df.empty:
                    _clean_columns(df)
                    sanitize_dataset_columns(df)
                    schemas.append(_profile_dataframe_schema(df, base_name, org_id))
                    df.to_csv(filepath, index=False)
                    saved_files.append(filename)

            elif ext in (".xlsx", ".xls"):
                should_delete = False
                with pd.ExcelFile(filepath) as xl:
                    sheets = xl.sheet_names
                    if len(sheets) == 1:
                        df = xl.parse(sheets[0])
                        if df is not None and not df.empty:
                            _clean_columns(df)
                            sanitize_dataset_columns(df)
                            schemas.append(_profile_dataframe_schema(df, base_name, org_id))
                            saved_files.append(filename)
                    else:
                        should_delete = True
                        for sheet in sheets:
                            df = xl.parse(sheet)
                            if df.empty:
                                continue
                            _clean_columns(df)
                            sanitize_dataset_columns(df)
                            sheet_san    = sanitize_table_name(sheet)
                            dataset_name = f"{base_name}_{sheet_san}" if sheet_san else base_name
                            schemas.append(_profile_dataframe_schema(df, dataset_name, org_id))
                            csv_fname = f"{dataset_name}.csv"
                            df.to_csv(os.path.join(storage_dir, csv_fname), index=False)
                            saved_files.append(csv_fname)

                if should_delete:
                    try:
                        os.remove(filepath)
                    except Exception as _re:
                        logger.warning(f"Failed to delete original Excel file {filepath}: {_re}")

        if not saved_files and not schemas:
            raise Exception("No valid files to process.")

        # Save schema.json for the agent
        schemas_filepath = os.path.join(storage_dir, "schema.json")
        with open(schemas_filepath, "w", encoding="utf-8") as sf:
            json.dump(schemas, sf, indent=2, ensure_ascii=False)

        # ── Step 4: Run DatasetSchemaAgent to generate table_creation.sql ─────
        try:
            from agents.dataset_schema_agent import DatasetSchemaAgent
            agent      = DatasetSchemaAgent()
            sql_output = agent.run(schemas_filepath)
        except Exception as ae:
            logger.error(f"Failed to run DatasetSchemaAgent: {ae}")
            raise Exception(f"Failed to generate table creation SQL: {ae}")

        if not sql_output:
            raise Exception("Schema agent failed to generate SQL statements.")

        # ── Step 5: Create schema ─────────────────────────────────────────────
        with engine.connect() as conn:
            conn.execute(text(f'CREATE SCHEMA "{schema_name}"'))
            conn.commit()
        logger.info(f"Created schema '{schema_name}' for org='{org_id}'")

        # ── Step 6: Execute the agent-generated SQL script in the schema ──────
        sql_file_path = os.path.join(storage_dir, "table_creation.sql")
        if not os.path.exists(sql_file_path):
            sql_file_path = os.path.join(storage_dir, "create_table.sql")

        with open(sql_file_path, "r", encoding="utf-8") as sf:
            sql_script = sf.read()
        with engine.connect() as conn:
            with conn.begin():
                conn.execute(text(f'SET search_path TO "{schema_name}";\n' + sql_script))
        logger.info(f"Ran table SQL script inside schema '{schema_name}'")

        # ── Step 7: Load files as tables into the schema ──────────────────────
        final_files = [
            f for f in os.listdir(storage_dir)
            if f not in ("schema.json", "table_creation.sql", "create_table.sql")
        ]
        final_files = _sort_files_by_dependencies(final_files, sql_script)
        
        for filename in final_files:
            filepath   = os.path.join(storage_dir, filename)
            ext        = os.path.splitext(filename)[1].lower()
            table_name = sanitize_table_name(os.path.splitext(filename)[0])

            if ext == ".csv":
                df = _read_csv(filepath)
                if df is None or df.empty:
                    continue
                _clean_columns(df)
                sanitize_dataset_columns(df)
                _infer_and_convert_schema(df)
                df.to_sql(name=table_name, con=engine, schema=schema_name,
                          if_exists="append", index=False)
                logger.info(f"Loaded '{table_name}' into schema '{schema_name}'")

            elif ext in (".xlsx", ".xls"):
                base_name = sanitize_table_name(os.path.splitext(filename)[0])
                with pd.ExcelFile(filepath) as xl:
                    sheets = xl.sheet_names
                    if len(sheets) == 1:
                        df = xl.parse(sheets[0])
                        if not df.empty:
                            _clean_columns(df)
                            sanitize_dataset_columns(df)
                            _infer_and_convert_schema(df)
                            df.to_sql(name=base_name, con=engine, schema=schema_name,
                                      if_exists="append", index=False)
                            logger.info(f"Loaded single-sheet '{filename}' as '{base_name}'")
                    else:
                        for sheet in sheets:
                            df = xl.parse(sheet)
                            if df.empty:
                                continue
                            _clean_columns(df)
                            sanitize_dataset_columns(df)
                            _infer_and_convert_schema(df)
                            sheet_san  = sanitize_table_name(sheet)
                            table_name = sheet_san if sheet_san else base_name
                            df.to_sql(name=table_name, con=engine, schema=schema_name,
                                      if_exists="append", index=False)
                            logger.info(f"Loaded sheet '{sheet}' as '{table_name}'")

        # Clean up storage and engine
        shutil.rmtree(storage_dir, ignore_errors=True)
        engine.dispose()
        engine = None

        # Register in connection manager pool
        from pipeline.connection_manager import register_db as cm_register_db
        cm_register_db(
            db_id=db_id,
            db_type="postgresql",
            host=ds_host,
            port=int(ds_port),
            database=ds_dbname,
            schema_name=schema_name,
            username=ds_user,
            password=ds_pass,
            ssl_mode=ssl_mode,
            org_id=org_id,
        )

        # Trigger metadata sync
        if not is_testing:
            from pipeline.metadata_pipeline import MetadataPipeline
            pipeline = MetadataPipeline()
            pipeline.run(
                db_id=db_id,
                org_id=org_id,
                db_type="postgresql",
                schema_name=schema_name,
                user_id=user_id
            )
            logger.info(f"Triggered metadata sync in background for upload db_id='{db_id}'")
        else:
            db_registry.update_sync_status(db_id, "synced")

    except Exception as e:
        logger.error(f"Background upload processing failed for db_id='{db_id}': {e}")
        logger.error(traceback.format_exc())
        if engine is not None:
            try:
                _drop_schema(engine, schema_name)
            except Exception:
                pass
            engine.dispose()
        
        # Mark as failed in the registry
        try:
            db_registry.update_sync_status(db_id, "error")
        except Exception as _re:
            logger.error(f"Failed to update sync status to error: {_re}")

        # Create fail notification
        try:
            from api.routes.notifications.store import create_notification
            create_notification(
                org_id=org_id,
                user_id=user_id,
                type="sync_failed",
                message=f'Dataset "{display_name}" upload/processing failed: {e}',
                metadata={"db_id": db_id, "db_name": display_name, "status": "failed"},
            )
        except Exception as _ne:
            logger.warning(f"Background upload fail notification failed: {_ne}")


def init_upload_routes(blueprint, db_registry) -> None:
    """Register upload routes on the given blueprint."""

    @blueprint.route("/upload-datasets", methods=["POST"])
    @require_auth
    def upload_datasets():
        """
        Upload local dataset files (CSV, XLSX) synchronously to temp directory,
        register in db_registry with status 'uploading', and trigger background thread
        to process schema profiling, SQL script execution, data loading and metadata sync.
        """
        try:
            org_id  = getattr(g, "org_id",  None)
            user_id = getattr(g, "user_id", None)

            if not org_id or not user_id:
                return jsonify({"success": False, "error": "Unauthorized session."}), 401

            import uuid

            display_name  = request.form.get("display_name")  or request.args.get("display_name")

            if not display_name:
                return jsonify({"success": False, "error": "Display name is required."}), 400

            # Reject duplicate display names for this user+org (case-insensitive)
            if db_registry.display_name_exists(org_id, user_id, display_name):
                return jsonify({
                    "success": False,
                    "error": f"A connection named \"{display_name}\" already exists. Please choose a different name."
                }), 400

            # Always generate a unique UUID for database_name
            db_uuid = str(uuid.uuid4())
            database_name = db_uuid
            safe_db_name = db_uuid.replace("-", "_").lower()

            # ── Build schema name (max 63 chars) ──────────────────────────────
            # Format: upl_{org_slug}_{uuid_slug}
            # Lengths: 4 (upl_) + 22 (org_slug) + 1 (_) + 36 (uuid_slug) = 63 chars max (PG limit)
            org_clean = re.sub(r'[^a-zA-Z0-9]', '_', org_id).lower()
            org_slug  = org_clean[:22].strip('_')
            uuid_slug = db_uuid.replace("-", "_").lower()
            schema_name = f"upl_{org_slug}_{uuid_slug}"

            # ── Parse DATABASE_URL for connection details ─────────────────────
            db_url_raw = os.getenv("DATABASE_URL", "")
            if not db_url_raw:
                return jsonify({"success": False, "error": "DATABASE_URL not configured."}), 500

            parsed    = urlparse(db_url_raw)
            ds_host   = parsed.hostname
            ds_port   = parsed.port or 5432
            ds_user   = parsed.username
            ds_pass   = parsed.password
            ds_dbname = parsed.path.lstrip("/")
            qs        = parse_qs(parsed.query)
            ssl_mode  = qs.get("sslmode", [""])[0] in ("require", "verify-full", "verify-ca")

            # ── Step 1: Validate files synchronously before returning ─────────
            uploaded_files = [
                f for key in request.files
                for f in request.files.getlist(key)
                if f and f.filename
            ]
            if not uploaded_files:
                return jsonify({"success": False, "error": "No files selected."}), 400

            # ── Step 2: Save uploaded files synchronously to temp storage ─────
            _here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            storage_dir = os.path.join(_here, "dataset_storage", org_id, user_id, safe_db_name)
            os.makedirs(storage_dir, exist_ok=True)

            for file in uploaded_files:
                filename = os.path.basename(file.filename)
                if not filename or filename in ('.', '..'):
                    continue
                filepath = os.path.join(storage_dir, filename)
                file.save(filepath)

            # ── Step 3: Register as a virtual DB in the registry with status 'uploading' ──
            db_config = {
                "org_id":        org_id,
                "user_id":       user_id,
                "display_name":  display_name,
                "db_type":       "postgresql",
                "host":          ds_host,
                "port":          int(ds_port),
                "database_name": ds_dbname,
                "username":      ds_user,
                "password":      ds_pass,
                "ssl_mode":      ssl_mode,
                "schema_name":   schema_name,
                "provider":      "local_upload",
            }
            db_id = db_registry.register_db(db_config)
            db_registry.update_sync_status(db_id, "uploading")

            # ── Step 4: Kick off background processing thread ────────────────
            is_testing = current_app.config.get("TESTING", False)
            t = threading.Thread(
                target=_process_upload_background,
                args=(
                    db_id, org_id, user_id, display_name, database_name, safe_db_name,
                    schema_name, storage_dir, ds_host, int(ds_port), ds_dbname,
                    ds_user, ds_pass, ssl_mode, is_testing
                ),
                daemon=True,
            )
            t.start()

            return jsonify({
                "success": True,
                "db_id":   db_id,
                "message": "Dataset upload and processing has started in the background.",
            }), 200

        except Exception as e:
            logger.error(f"upload_datasets error: {e}")
            logger.error(traceback.format_exc())
            if engine is not None:
                engine.dispose()
            return jsonify({"success": False, "error": str(e)}), 500

    @blueprint.route("/list-datasets", methods=["GET"])
    @require_auth
    def list_datasets():
        """List pre-processed datasets stored under dataset_storage for this user."""
        try:
            import datetime
            org_id  = getattr(g, "org_id",  None) or request.args.get("org_id")
            user_id = getattr(g, "user_id", None)
            if not org_id or not user_id:
                return jsonify({"success": False, "error": "Unauthorized session."}), 401

            _here            = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            user_storage_dir = os.path.join(_here, "dataset_storage", org_id, user_id)

            datasets = []
            if os.path.exists(user_storage_dir):
                for folder in sorted(os.listdir(user_storage_dir)):
                    folder_path = os.path.join(user_storage_dir, folder)
                    if os.path.isdir(folder_path):
                        stat         = os.stat(folder_path)
                        created_time = datetime.datetime.fromtimestamp(stat.st_ctime).isoformat()
                        datasets.append({
                            "display_name":  folder,
                            "db_type":       "local_file",
                            "sync_status":   "synced",
                            "created_at":    created_time,
                            "host":          "local",
                            "port":          0,
                            "database_name": folder,
                            "schema_name":   "local",
                            "is_local":      True,
                        })

            return jsonify({"success": True, "datasets": datasets}), 200
        except Exception as e:
            logger.error(f"list_datasets error: {e}")
            logger.error(traceback.format_exc())
            return jsonify({"success": False, "error": str(e)}), 500

    @blueprint.route("/preprocess-dataset", methods=["POST"])
    @require_auth
    def preprocess_dataset():
        """
        Save uploaded files, extract all sheets, profile schemas, and persist them
        under dataset_storage/org_id/user_id/display_name/ without touching PostgreSQL.
        Returns schema metadata and a table_creation.sql generated by the AI agent.
        """
        try:
            org_id  = getattr(g, "org_id",  None)
            user_id = getattr(g, "user_id", None)

            if not org_id or not user_id:
                return jsonify({"success": False, "error": "Unauthorized session."}), 401

            display_name = request.form.get("display_name") or request.args.get("display_name")
            if not display_name:
                return jsonify({"success": False, "error": "Display name is required."}), 400

            safe_display_name = re.sub(r'[^a-zA-Z0-9_]', '_', display_name).strip('_')
            if not safe_display_name:
                return jsonify({"success": False, "error": "Invalid display name."}), 400

            uploaded_files = [
                f for key in request.files
                for f in request.files.getlist(key)
                if f and f.filename
            ]
            if not uploaded_files:
                return jsonify({"success": False, "error": "No files selected."}), 400

            _here       = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            storage_dir = os.path.join(_here, "dataset_storage", org_id, user_id, safe_display_name)
            os.makedirs(storage_dir, exist_ok=True)

            processed_datasets = []
            schemas             = []

            for file in uploaded_files:
                filename = os.path.basename(file.filename)
                if not filename or filename in ('.', '..'):
                    continue

                filepath  = os.path.join(storage_dir, filename)
                file.save(filepath)

                ext       = os.path.splitext(filename)[1].lower()
                base_name = sanitize_table_name(os.path.splitext(filename)[0])

                if ext == ".csv":
                    df = _read_csv(filepath)
                    if df is not None and not df.empty:
                        _clean_columns(df)
                        sanitize_dataset_columns(df)
                        schema_meta = _profile_dataframe_schema(df, base_name, org_id)
                        schemas.append(schema_meta)
                        df.to_csv(filepath, index=False)
                        processed_datasets.append({
                            "source_file":  filename,
                            "dataset_name": base_name,
                            "type":         "csv",
                            "csv_file":     filename,
                            "rows":         len(df),
                            "columns":      len(df.columns),
                        })

                elif ext in (".xlsx", ".xls"):
                    should_delete = False
                    with pd.ExcelFile(filepath) as xl:
                        sheets = xl.sheet_names
                        if len(sheets) == 1:
                            sheet = sheets[0]
                            df    = xl.parse(sheet)
                            if df is not None and not df.empty:
                                _clean_columns(df)
                                sanitize_dataset_columns(df)
                                schemas.append(_profile_dataframe_schema(df, base_name, org_id))
                                processed_datasets.append({
                                    "source_file":  filename,
                                    "dataset_name": base_name,
                                    "sheet_name":   sheet,
                                    "type":         "excel_sheet",
                                    "csv_file":     None,
                                    "rows":         len(df),
                                    "columns":      len(df.columns),
                                })
                        else:
                            should_delete = True
                            for sheet in sheets:
                                df = xl.parse(sheet)
                                if df.empty:
                                    continue
                                _clean_columns(df)
                                sanitize_dataset_columns(df)
                                sheet_san    = sanitize_table_name(sheet)
                                dataset_name = f"{base_name}_{sheet_san}" if sheet_san else base_name
                                schemas.append(_profile_dataframe_schema(df, dataset_name, org_id))
                                csv_fname = f"{dataset_name}.csv"
                                df.to_csv(os.path.join(storage_dir, csv_fname), index=False)
                                processed_datasets.append({
                                    "source_file":  filename,
                                    "dataset_name": dataset_name,
                                    "sheet_name":   sheet,
                                    "type":         "excel_sheet",
                                    "csv_file":     csv_fname,
                                    "rows":         len(df),
                                    "columns":      len(df.columns),
                                })

                    if should_delete:
                        try:
                            os.remove(filepath)
                        except Exception as _re:
                            logger.warning(f"Failed to delete original Excel file {filepath}: {_re}")

            # Persist schema metadata
            schemas_filepath = os.path.join(storage_dir, "schema.json")
            with open(schemas_filepath, "w", encoding="utf-8") as sf:
                json.dump(schemas, sf, indent=2, ensure_ascii=False)

            # Run DatasetSchemaAgent to generate table_creation.sql
            try:
                from agents.dataset_schema_agent import DatasetSchemaAgent
                agent = DatasetSchemaAgent()
                agent.run(schemas_filepath)
            except Exception as ae:
                logger.error(f"Failed to run DatasetSchemaAgent in preprocess_dataset: {ae}")

            final_files = [f for f in os.listdir(storage_dir) if f != "schema.json"]

            return jsonify({
                "success":           True,
                "message":           "Successfully preprocessed file(s).",
                "storage_directory": storage_dir,
                "saved_files":       final_files,
                "datasets":          processed_datasets,
                "schema":            schemas,
            }), 200

        except Exception as e:
            logger.error(f"preprocess_dataset error: {e}")
            logger.error(traceback.format_exc())
            return jsonify({"success": False, "error": str(e)}), 500


# ── Private helpers ───────────────────────────────────────────────────────────

def _drop_schema(engine, schema_name: str) -> None:
    """Drop a schema and all its tables — used for cleanup on failure."""
    try:
        with engine.connect() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE'))
            conn.commit()
        logger.info(f"Dropped schema '{schema_name}' during cleanup.")
    except Exception as e:
        logger.warning(f"Could not drop schema '{schema_name}': {e}")


def _read_csv(filepath: str):
    """Try multiple encodings to read a CSV. Returns None on failure."""
    for enc in ("utf-8", "windows-1252", "latin-1"):
        try:
            return pd.read_csv(filepath, encoding=enc, low_memory=False)
        except UnicodeDecodeError:
            continue
    return None


def _clean_columns(df) -> None:
    """Sanitize column names in-place: strip whitespace, replace blank names."""
    df.columns = [
        str(c).strip() if str(c) not in ("", "nan") else f"col_{i}"
        for i, c in enumerate(df.columns)
    ]


def sanitize_dataset_columns(df) -> None:
    """
    Normalize DataFrame column names for safe, unquoted SQL usage:
    - Lowercase all names
    - Replace every non-alphanumeric character (spaces, /, -, ., (, ) …) with _
    - Collapse consecutive underscores into one
    - Strip leading/trailing underscores
    - Prepend 'col_' if the name starts with a digit
    - Resolve duplicates by appending _1, _2, etc.

    Result: every column name is a plain lowercase snake_case identifier that
    PostgreSQL/MySQL accept without double-quoting.
    """
    new_columns = []
    seen = {}
    for col in df.columns:
        c_str = str(col).strip().lower()
        # Replace every character that is not a-z, 0-9 with an underscore
        c_str = re.sub(r'[^a-z0-9]+', '_', c_str)
        # Collapse consecutive underscores
        c_str = re.sub(r'_+', '_', c_str)
        # Strip leading/trailing underscores
        c_str = c_str.strip('_')
        if not c_str:
            c_str = "column"
        # SQL identifiers must not start with a digit
        if c_str[0].isdigit():
            c_str = f"col_{c_str}"
        if c_str in seen:
            seen[c_str] += 1
            c_str = f"{c_str}_{seen[c_str]}"
        else:
            seen[c_str] = 0
        new_columns.append(c_str)
    df.columns = new_columns


def _infer_and_convert_schema(df) -> dict:
    """
    Infers the types of columns in df, converts the DataFrame columns in-place,
    and returns a mapping of column names to SQLAlchemy data types.
    """
    from sqlalchemy.types import Text, Date, TIMESTAMP, BigInteger, Float, Boolean
    import datetime

    dtypes_map = {}

    for col in df.columns:
        dt = df[col].dtype

        if dt == 'object':
            df[col] = df[col].apply(lambda x: str(x).strip() if pd.notnull(x) else x)
            df[col] = df[col].apply(
                lambda x: None if (pd.isnull(x) or str(x).lower() in ("", "nan", "none", "null", "n/a", "na", "-")) else x
            )
            df[col] = df[col].infer_objects()
            dt = df[col].dtype

        non_null_series = df[col].dropna()
        non_null_count  = len(non_null_series)

        if non_null_count == 0:
            dtypes_map[col] = Text()
            continue

        if pd.api.types.is_integer_dtype(dt):
            dtypes_map[col] = BigInteger()
            continue

        if pd.api.types.is_float_dtype(dt):
            dtypes_map[col] = Float()
            continue

        if pd.api.types.is_datetime64_any_dtype(dt):
            try:
                if (df[col].dropna().dt.time == datetime.time(0, 0)).all():
                    dtypes_map[col] = Date()
                else:
                    dtypes_map[col] = TIMESTAMP()
            except Exception:
                dtypes_map[col] = TIMESTAMP()
            continue

        if pd.api.types.is_bool_dtype(dt):
            dtypes_map[col] = Boolean()
            continue

        # 1. Try numeric
        try:
            converted_num = pd.to_numeric(df[col], errors='coerce')
            if converted_num.notna().sum() == non_null_count:
                has_leading_zero = False
                for val in non_null_series:
                    val_str = str(val).strip()
                    if val_str.startswith('0') and len(val_str) > 1 and not val_str.startswith('0.'):
                        has_leading_zero = True
                        break
                if not has_leading_zero:
                    if (converted_num.dropna() % 1 == 0).all():
                        df[col] = converted_num.astype('Int64')
                        dtypes_map[col] = BigInteger()
                    else:
                        df[col] = converted_num.astype('float64')
                        dtypes_map[col] = Float()
                    continue
        except Exception:
            pass

        # 2. Try datetime/date
        try:
            converted_date = pd.to_datetime(df[col], errors='coerce', format='mixed')
            if converted_date.notna().sum() == non_null_count:
                if (converted_date.dropna().dt.time == datetime.time(0, 0)).all():
                    df[col] = converted_date
                    dtypes_map[col] = Date()
                else:
                    df[col] = converted_date
                    dtypes_map[col] = TIMESTAMP()
                continue
        except Exception:
            pass

        dtypes_map[col] = Text()

    return dtypes_map


def _profile_dataframe_schema(df: pd.DataFrame, table_name: str, org_id: str) -> dict:
    """Generate metadata profile for a DataFrame: types, cardinality, sample values."""
    columns_meta = []

    for col in df.columns:
        series     = df[col]
        non_null   = series.dropna()
        n_non_null = len(non_null)
        dt         = series.dtype

        inferred_type = "text"
        if pd.api.types.is_integer_dtype(dt):
            inferred_type = "integer"
        elif pd.api.types.is_float_dtype(dt):
            inferred_type = "integer" if (n_non_null > 0 and (non_null % 1 == 0).all()) else "float"
        elif pd.api.types.is_datetime64_any_dtype(dt):
            inferred_type = "datetime"
        elif pd.api.types.is_bool_dtype(dt):
            inferred_type = "boolean"
        else:
            try:
                converted_num = pd.to_numeric(non_null, errors='coerce')
                if converted_num.notna().sum() == n_non_null:
                    inferred_type = "integer" if (converted_num % 1 == 0).all() else "float"
            except Exception:
                pass
            if inferred_type == "text":
                try:
                    converted_date = pd.to_datetime(non_null, errors='coerce', format='mixed')
                    if converted_date.notna().sum() == n_non_null:
                        inferred_type = "datetime"
                except Exception:
                    pass

        distinct_vals      = non_null.unique()
        card               = len(distinct_vals)
        total_rows         = len(df)
        unique_percentage  = round((card / total_rows) * 100.0, 2) if total_rows > 0 else 0.0
        is_categorical     = inferred_type in ("text", "integer", "boolean") and card <= 50 and n_non_null > 0
        sample_values      = [str(x) for x in non_null.sample(n=min(5, n_non_null)).tolist()] if n_non_null > 0 else []

        min_value = max_value = None
        if inferred_type in ("integer", "float") and n_non_null > 0:
            try:
                num_series = pd.to_numeric(non_null, errors='coerce').dropna()
                if not num_series.empty:
                    min_value = int(num_series.min()) if inferred_type == "integer" else float(num_series.min())
                    max_value = int(num_series.max()) if inferred_type == "integer" else float(num_series.max())
            except Exception:
                pass

        col_meta = {
            "name":               str(col),
            "inferred_type":      inferred_type,
            "is_categorical":     is_categorical,
            "unique_percentage":  unique_percentage,
            "sample_values":      sample_values,
        }
        if min_value is not None:
            col_meta["min_value"] = min_value
        if max_value is not None:
            col_meta["max_value"] = max_value
        columns_meta.append(col_meta)

    return {
        "table_name":  table_name,
        "org_id":      org_id,
        "db_type":     "local_file",
        "schema_name": "local",
        "description": f"Preprocessed dataset table/sheet: {table_name}",
        "columns":     columns_meta,
    }

def _sort_files_by_dependencies(files: list, sql_script: str) -> list:
    """Sort files topologically based on foreign key dependencies in the DDL SQL script."""
    # Map from sanitized table name to original file name
    table_to_file = {}
    for filename in files:
        table_name = sanitize_table_name(os.path.splitext(filename)[0])
        table_to_file[table_name] = filename
        
    table_names = list(table_to_file.keys())
    
    # Build dependency map: table -> set of parent tables it references
    dependencies = {t: set() for t in table_names}
    
    # Split the script into statements
    statements = sql_script.split(";")
    for stmt in statements:
        # Find the table being created in this statement
        create_match = re.search(r'CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?["`]?([a-zA-Z0-9_]+)["`]?', stmt, re.IGNORECASE)
        if not create_match:
            continue
        created_table = create_match.group(1)
        if created_table not in dependencies:
            continue
            
        # Find all REFERENCES "table" or REFERENCES table
        ref_matches = re.findall(r'REFERENCES\s+["`]?([a-zA-Z0-9_]+)["`]?', stmt, re.IGNORECASE)
        for ref_table in ref_matches:
            if ref_table in dependencies and ref_table != created_table:
                dependencies[created_table].add(ref_table)
                
    # Topological sort
    sorted_tables = []
    visited = set()
    temp_visited = set()
    
    def visit(table):
        if table in temp_visited:
            return  # Cycle detected, break to prevent infinite recursion
        if table not in visited:
            temp_visited.add(table)
            for dep in dependencies.get(table, []):
                visit(dep)
            temp_visited.remove(table)
            visited.add(table)
            sorted_tables.append(table)
            
    for table in table_names:
        visit(table)
        
    # Map back to filenames
    sorted_files = []
    for table in sorted_tables:
        sorted_files.append(table_to_file[table])
        
    # Any files not accounted for in table_names (just in case)
    for f in files:
        if f not in sorted_files:
            sorted_files.append(f)
            
    return sorted_files
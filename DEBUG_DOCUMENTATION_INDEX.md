# Dashboard Pipeline Debug Documentation Index

## 📋 Documentation Files

This package includes comprehensive debugging documentation for the dashboard generation pipeline. Here's where to find what you need:

### Quick Start (Start Here!)
- **[PIPELINE_DEBUG_SUMMARY.md](PIPELINE_DEBUG_SUMMARY.md)** - Overview and quick start guide
  - Implementation summary
  - Quick enablement instructions
  - What gets traced and where
  - Performance impact

### Detailed Guides
- **[PIPELINE_DEBUG_GUIDE.md](PIPELINE_DEBUG_GUIDE.md)** - Complete user guide
  - How to enable console and file tracing
  - Detailed explanation of what's traced
  - Component-specific tracing info
  - Debugging scenarios and solutions
  - Example output and format explanation

- **[TRACE_FILE_MANAGEMENT.md](TRACE_FILE_MANAGEMENT.md)** - File handling and analysis
  - Clearing and managing trace files
  - Parsing and searching traces
  - Performance analysis techniques
  - Automation scripts
  - Storage best practices

### Example Output
- **[EXAMPLE_PIPELINE_TRACE.txt](EXAMPLE_PIPELINE_TRACE.txt)** - Real-world trace example
  - Shows actual output format
  - Multiple component types (KPI, table, chart)
  - Success and configuration traces
  - Useful for understanding expected output

## 🚀 Quick Start Checklist

### Enable Debugging (1 minute)
```python
# In backend/api/routes/dashboard/executor.py

# Just console output:
PIPELINE_DEBUG_ENABLED = True
PIPELINE_TRACE_FILE = None

# Or with file output:
PIPELINE_DEBUG_ENABLED = True
PIPELINE_TRACE_FILE = "dashboard_trace.txt"
```

### Run Dashboard
- Trigger a dashboard generation request
- Watch console output or check trace file

### Disable When Done
```python
PIPELINE_DEBUG_ENABLED = False
PIPELINE_TRACE_FILE = None
```

## 📊 What Each Documentation File Covers

### PIPELINE_DEBUG_SUMMARY.md
```
├── Overview of changes
├── Files modified/created
├── Quick start examples
├── What gets traced (table)
├── Trace points diagram
├── Output examples
├── Performance impact
└── Common scenarios
```

### PIPELINE_DEBUG_GUIDE.md
```
├── How to enable
│  ├── Console mode
│  └── File dump mode
├── What gets traced
│  ├── Component config
│  ├── SQL execution
│  ├── Preprocessing
│  ├── Chart rendering
│  └── Error events
├── Output format examples
├── Component-specific tracing
├── Pipeline-level tracing
├── Useful scenarios
│  ├── SQL not executing
│  ├── Data lost in preprocessing
│  ├── Chart fails
│  └── KPI issues
├── Performance insights
└── Important notes
```

### TRACE_FILE_MANAGEMENT.md
```
├── Clearing trace files
├── Analyzing traces
│  ├── Search for components
│  ├── Error summary
│  ├── Track data flow
│  ├── Performance analysis
│  └── Row count changes
├── File organization
├── File size management
├── Multi-dashboard debugging
├── Automation examples
└── Quick reference
```

## 🔍 Find Documentation By Task

### I want to...

**...enable debugging**
→ See [PIPELINE_DEBUG_SUMMARY.md](PIPELINE_DEBUG_SUMMARY.md) "Quick Start"

**...understand what's traced**
→ See [PIPELINE_DEBUG_GUIDE.md](PIPELINE_DEBUG_GUIDE.md) "What Gets Traced"

**...see example output**
→ Check [EXAMPLE_PIPELINE_TRACE.txt](EXAMPLE_PIPELINE_TRACE.txt)

**...save traces to a file**
→ See [PIPELINE_DEBUG_GUIDE.md](PIPELINE_DEBUG_GUIDE.md) "Dump to Text File"

**...analyze trace files**
→ See [TRACE_FILE_MANAGEMENT.md](TRACE_FILE_MANAGEMENT.md) "Analyzing Trace Files"

**...debug a specific problem**
→ See [PIPELINE_DEBUG_GUIDE.md](PIPELINE_DEBUG_GUIDE.md) "Useful Debugging Scenarios"

**...manage trace file growth**
→ See [TRACE_FILE_MANAGEMENT.md](TRACE_FILE_MANAGEMENT.md) "File Organization"

**...understand performance impact**
→ See [PIPELINE_DEBUG_SUMMARY.md](PIPELINE_DEBUG_SUMMARY.md) "Performance Impact"

**...extract data from traces**
→ See [TRACE_FILE_MANAGEMENT.md](TRACE_FILE_MANAGEMENT.md) "Trace File Format Notes"

**...archive old traces**
→ See [TRACE_FILE_MANAGEMENT.md](TRACE_FILE_MANAGEMENT.md) "Automation Examples"

## 🛠️ Implementation Details

### Code Location
- **Modified**: `backend/api/routes/dashboard/executor.py`
  - Line 62: `PIPELINE_DEBUG_ENABLED` flag
  - Line 63: `PIPELINE_TRACE_FILE` flag
  - Lines 66-135: `_trace_step()` function
  - Throughout: Trace calls at key pipeline steps

### Trace Function Signature
```python
def _trace_step(
    step_name: str,              # e.g., "comp_id=chart_001 | sql_exec"
    step_type: str,              # "config", "sql_exec", "preprocess", "render", "error"
    inputs: dict = None,         # Input data to the step
    outputs: dict = None,        # Output/result from the step
    error: str = None            # Error message if failed
) -> None:
```

### Configuration Flags
```python
PIPELINE_DEBUG_ENABLED = False  # Toggle debugging on/off
PIPELINE_TRACE_FILE = None      # Set to filepath for file output
```

## 📈 Trace Coverage

### Component Types Traced
- ✅ **KPI Cards** - Full pipeline with float coercion
- ✅ **Data Tables** - SQL execution and rendering
- ✅ **Charts** - Including preprocessing and repair attempts
  - Line charts
  - Bar charts
  - Scatter charts
  - Histograms
  - Donut charts

### Pipeline Stages Traced
1. **Pipeline Start** - Configuration and setup
2. **Component Config** - Individual component setup
3. **SQL Execution** - Query and results
4. **Data Preprocessing** - Transformations and shape changes
5. **Chart Rendering** - HTML generation
6. **Error Handling** - Failures at each stage
7. **Pipeline Complete** - Summary statistics

## 📝 File Summary

| File | Purpose | Size | Type |
|------|---------|------|------|
| PIPELINE_DEBUG_SUMMARY.md | Overview | ~3 KB | Markdown |
| PIPELINE_DEBUG_GUIDE.md | Detailed usage | ~8 KB | Markdown |
| TRACE_FILE_MANAGEMENT.md | File handling | ~6 KB | Markdown |
| EXAMPLE_PIPELINE_TRACE.txt | Example output | ~4 KB | Text |
| DEBUG_DOCUMENTATION_INDEX.md | This file | ~3 KB | Markdown |
| executor.py (modified) | Implementation | n/a | Python |

## ✅ Verification Checklist

After enabling debug mode, verify by checking for:

- [ ] Console output shows traces (if PIPELINE_DEBUG_ENABLED=True)
- [ ] Trace file created (if PIPELINE_TRACE_FILE set)
- [ ] First trace shows "pipeline | org_id=..." 
- [ ] Component configs appear as traces
- [ ] SQL queries are logged with row counts
- [ ] DataFrame shapes shown before/after preprocessing
- [ ] Final pipeline summary shows component counts

## 🎯 Common Trace Identifiers

When searching traces, look for these identifiers:

- `pipeline | org_id=...` - Pipeline start
- `comp_id=... | type=kpi_card` - KPI card execution
- `comp_id=... | type=line_chart` - Line chart execution
- `sql_exec_` - SQL query and results
- `preprocess_` - Data transformation
- `render_` - Output generation
- `❌ ERROR` - Failure point
- `pipeline_complete` - Pipeline end

## 🔗 Related Code Files

These files interact with the tracing system:

- `backend/api/routes/dashboard/executor.py` - Trace calls added here
- `backend/api/routes/dashboard/chart_helpers.py` - Chart rendering (traced)
- `backend/api/routes/dashboard/sql_helpers.py` - SQL helpers (traced)
- `backend/services/preprocessor.py` - Data preprocessing (traced)

## 💡 Pro Tips

1. **Use grep for analysis**: `grep "comp_id=chart" trace.txt` finds specific components
2. **Monitor file size**: Trace files grow; archive old ones
3. **Unique filenames**: Use timestamps to avoid overwriting: `trace_$(date +%s).txt`
4. **Disable after debugging**: Always set both flags to False
5. **Performance testing**: Compare execution times with/without tracing

## 🐛 Troubleshooting

### Traces not showing up
1. Check `PIPELINE_DEBUG_ENABLED = True`
2. Verify dashboard is actually running
3. Check for error messages in logs
4. See [TRACE_FILE_MANAGEMENT.md](TRACE_FILE_MANAGEMENT.md) "Troubleshooting"

### Trace file not created
1. Check file path is writable
2. Ensure `PIPELINE_TRACE_FILE` has full path
3. Look for `[trace-file] failed to write` warnings
4. See [TRACE_FILE_MANAGEMENT.md](TRACE_FILE_MANAGEMENT.md) "Troubleshooting"

### Can't find expected traces
1. Verify step name in code matches what you're searching for
2. Use `grep "PIPELINE_TRACE:" trace.txt | head` to see actual format
3. Check component completed (traces only appear at trace calls)

## 📚 Reading Order Recommendation

For new users, read in this order:

1. **PIPELINE_DEBUG_SUMMARY.md** (5 min) - Get overview
2. **PIPELINE_DEBUG_GUIDE.md** (10 min) - Detailed walkthrough
3. **EXAMPLE_PIPELINE_TRACE.txt** (5 min) - See real output
4. **TRACE_FILE_MANAGEMENT.md** (10 min) - Learn file handling
5. Enable debugging and run a dashboard (5 min) - Hands-on experience

**Total: ~35 minutes** to full understanding

## 📞 Support

If you encounter issues:

1. Check troubleshooting sections in respective docs
2. Search traces for `❌ ERROR` and matching component
3. Review [PIPELINE_DEBUG_GUIDE.md](PIPELINE_DEBUG_GUIDE.md) scenarios section
4. Enable both console and file output for maximum visibility

---

**Last Updated**: 2026-06-25
**Implementation**: Dashboard Pipeline Tracing System v1.0

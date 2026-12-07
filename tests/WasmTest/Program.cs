using System.Runtime.InteropServices;

string? expectedVersion = args.Length > 0 && !string.IsNullOrWhiteSpace(args[0]) ? args[0].Trim() : null;

IntPtr verPtr = NativeSqlite.sqlite3_libversion();
string actualVersion = Marshal.PtrToStringUTF8(verPtr) ?? string.Empty;
Console.WriteLine($"WASM SQLite version: {actualVersion}");
if (expectedVersion is not null && !string.Equals(actualVersion, expectedVersion, StringComparison.Ordinal))
{
    throw new Exception($"Version mismatch: expected '{expectedVersion}', got '{actualVersion}'.");
}

int threadsafe = NativeSqlite.sqlite3_threadsafe();
Console.WriteLine($"WASM sqlite3_threadsafe: {threadsafe}");
if (threadsafe != 0)
{
    throw new Exception($"Expected THREADSAFE=0 on browser-wasm, got {threadsafe}.");
}

string[] requiredOptions =
[
    "ENABLE_COLUMN_METADATA",
    "ENABLE_FTS5",
    "ENABLE_RTREE",
    "ENABLE_GEOPOLY",
    "ENABLE_MATH_FUNCTIONS",
    "ENABLE_PERCENTILE",
    "ENABLE_SESSION",
];

foreach (var opt in requiredOptions)
{
    if (NativeSqlite.sqlite3_compileoption_used(opt) != 1)
    {
        throw new Exception($"Missing required WASM compile option: {opt}");
    }
}

int rc = NativeSqlite.sqlite3_open(":memory:", out IntPtr db);
if (rc != 0 || db == IntPtr.Zero)
{
    throw new Exception($"sqlite3_open failed with rc={rc}");
}

try
{
    ExecSql(db, "CREATE TABLE items (id INTEGER PRIMARY KEY, score REAL); INSERT INTO items (score) VALUES (16.0);");
    ExecSql(db, "CREATE VIRTUAL TABLE docs USING fts5(body); INSERT INTO docs VALUES ('wasm sqlite relink ok');");
    ExecSql(db, "CREATE VIRTUAL TABLE boxes USING rtree(id, minX, maxX, minY, maxY); INSERT INTO boxes VALUES (1, 0.0, 10.0, 0.0, 10.0);");

    long hits = QueryInt64(db, "SELECT count(*) FROM docs WHERE docs MATCH 'wasm';");
    if (hits != 1)
    {
        throw new Exception($"Expected 1 FTS5 hit in WASM, got {hits}.");
    }

    long rtreeHits = QueryInt64(db, "SELECT count(*) FROM boxes WHERE minX <= 5.0 AND maxX >= 5.0;");
    if (rtreeHits != 1)
    {
        throw new Exception($"Expected 1 RTree hit in WASM, got {rtreeHits}.");
    }

    long mathVal = QueryInt64(db, "SELECT CAST(sqrt(score) AS INTEGER) FROM items;");
    if (mathVal != 4)
    {
        throw new Exception($"Expected sqrt(16)=4 in WASM, got {mathVal}.");
    }
}
finally
{
    NativeSqlite.sqlite3_close(db);
}

Console.WriteLine("All WASM SQLite tests PASSED!");

static void ExecSql(IntPtr db, string sql)
{
    int rc = NativeSqlite.sqlite3_exec(db, sql, IntPtr.Zero, IntPtr.Zero, out IntPtr errPtr);
    if (rc != 0)
    {
        string err = errPtr != IntPtr.Zero ? (Marshal.PtrToStringUTF8(errPtr) ?? string.Empty) : "unknown error";
        if (errPtr != IntPtr.Zero)
        {
            NativeSqlite.sqlite3_free(errPtr);
        }
        throw new Exception($"sqlite3_exec failed (rc={rc}): {err}");
    }
}

static long QueryInt64(IntPtr db, string sql)
{
    int rc = NativeSqlite.sqlite3_prepare_v2(db, sql, -1, out IntPtr stmt, IntPtr.Zero);
    if (rc != 0 || stmt == IntPtr.Zero)
    {
        throw new Exception($"sqlite3_prepare_v2 failed (rc={rc}) for: {sql}");
    }

    try
    {
        int stepRc = NativeSqlite.sqlite3_step(stmt);
        if (stepRc != 100) // SQLITE_ROW
        {
            throw new Exception($"Expected SQLITE_ROW (100), got {stepRc} for: {sql}");
        }
        return NativeSqlite.sqlite3_column_int64(stmt, 0);
    }
    finally
    {
        NativeSqlite.sqlite3_finalize(stmt);
    }
}

internal static partial class NativeSqlite
{
    [DllImport("e_sqlite3", CallingConvention = CallingConvention.Cdecl)]
    internal static extern IntPtr sqlite3_libversion();

    [DllImport("e_sqlite3", CallingConvention = CallingConvention.Cdecl)]
    internal static extern int sqlite3_threadsafe();

    [DllImport("e_sqlite3", CallingConvention = CallingConvention.Cdecl)]
    internal static extern int sqlite3_compileoption_used([MarshalAs(UnmanagedType.LPUTF8Str)] string optionName);

    [DllImport("e_sqlite3", CallingConvention = CallingConvention.Cdecl)]
    internal static extern int sqlite3_open([MarshalAs(UnmanagedType.LPUTF8Str)] string filename, out IntPtr ppDb);

    [DllImport("e_sqlite3", CallingConvention = CallingConvention.Cdecl)]
    internal static extern int sqlite3_close(IntPtr db);

    [DllImport("e_sqlite3", CallingConvention = CallingConvention.Cdecl)]
    internal static extern int sqlite3_exec(IntPtr db, [MarshalAs(UnmanagedType.LPUTF8Str)] string sql, IntPtr callback, IntPtr arg, out IntPtr errmsg);

    [DllImport("e_sqlite3", CallingConvention = CallingConvention.Cdecl)]
    internal static extern void sqlite3_free(IntPtr ptr);

    [DllImport("e_sqlite3", CallingConvention = CallingConvention.Cdecl)]
    internal static extern int sqlite3_prepare_v2(IntPtr db, [MarshalAs(UnmanagedType.LPUTF8Str)] string sql, int nByte, out IntPtr ppStmt, IntPtr pzTail);

    [DllImport("e_sqlite3", CallingConvention = CallingConvention.Cdecl)]
    internal static extern int sqlite3_step(IntPtr stmt);

    [DllImport("e_sqlite3", CallingConvention = CallingConvention.Cdecl)]
    internal static extern long sqlite3_column_int64(IntPtr stmt, int iCol);

    [DllImport("e_sqlite3", CallingConvention = CallingConvention.Cdecl)]
    internal static extern int sqlite3_finalize(IntPtr stmt);
}

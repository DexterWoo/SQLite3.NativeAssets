using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using Microsoft.Data.Sqlite;

string? expectedVersion = null;
bool expectAot = false;

foreach (var arg in args)
{
    if (string.Equals(arg, "--expect-aot", StringComparison.Ordinal))
    {
        expectAot = true;
    }
    else if (!string.IsNullOrWhiteSpace(arg) && expectedVersion is null)
    {
        expectedVersion = arg.Trim();
    }
}

SQLitePCL.raw.SetProvider(new SQLitePCL.SQLite3Provider_e_sqlite3());

Console.WriteLine($"OS: {RuntimeInformation.OSDescription}");
Console.WriteLine($"Arch: {RuntimeInformation.ProcessArchitecture}");
Console.WriteLine($"Is64BitProcess: {Environment.Is64BitProcess}");
#if NET5_0_OR_GREATER
Console.WriteLine($"RID: {RuntimeInformation.RuntimeIdentifier}");
Console.WriteLine($"IsDynamicCodeSupported: {RuntimeFeature.IsDynamicCodeSupported}");
if (expectAot && RuntimeFeature.IsDynamicCodeSupported)
{
    throw new Exception("Expected NativeAOT execution (IsDynamicCodeSupported == false), but dynamic code is supported.");
}
#else
if (expectAot)
{
    throw new Exception("--expect-aot is only supported on .NET 5+.");
}
#endif

using var conn = new SqliteConnection("Data Source=:memory:");
conn.Open();

// 1. Check SQLite version
string actualVersion;
using (var cmd = new SqliteCommand("SELECT sqlite_version();", conn))
{
    actualVersion = Convert.ToString(cmd.ExecuteScalar()) ?? string.Empty;
}
Console.WriteLine($"SQLite version: {actualVersion}");
if (expectedVersion is not null && !string.Equals(actualVersion, expectedVersion, StringComparison.Ordinal))
{
    throw new Exception($"Version mismatch: expected '{expectedVersion}', got '{actualVersion}'.");
}

// 2. Check compile options
var compileOptions = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
using (var cmd = new SqliteCommand("PRAGMA compile_options;", conn))
using (var reader = cmd.ExecuteReader())
{
    while (reader.Read())
    {
        compileOptions.Add(reader.GetString(0));
    }
}

string[] coreOptions =
[
    "ENABLE_BYTECODE_VTAB",
    "ENABLE_CARRAY",
    "ENABLE_COLUMN_METADATA",
    "ENABLE_DBPAGE_VTAB",
    "ENABLE_DBSTAT_VTAB",
    "ENABLE_FTS3",
    "ENABLE_FTS5",
    "ENABLE_GEOPOLY",
    "ENABLE_MATH_FUNCTIONS",
    "ENABLE_PERCENTILE",
    "ENABLE_PREUPDATE_HOOK",
    "ENABLE_RBU",
    "ENABLE_RTREE",
    "ENABLE_SESSION",
    "ENABLE_STMTVTAB",
    "THREADSAFE=1",
];

foreach (var opt in coreOptions)
{
    if (!compileOptions.Contains(opt))
    {
        throw new Exception($"Missing required core compile option: {opt}");
    }
}

int verifiedCount = coreOptions.Length;
if (!RuntimeInformation.IsOSPlatform(OSPlatform.Windows))
{
    string[] nonWindowsOptions =
    [
        "ENABLE_FTS3_PARENTHESIS",
        "ENABLE_FTS4",
        "ENABLE_SNAPSHOT",
        "USE_URI",
    ];
    foreach (var opt in nonWindowsOptions)
    {
        if (!compileOptions.Contains(opt))
        {
            throw new Exception($"Missing required non-Windows compile option: {opt}");
        }
    }
    verifiedCount += nonWindowsOptions.Length;
}

Console.WriteLine($"Verified {verifiedCount} compile options ({compileOptions.Count} total).");

// 3. Check CRUD, transactions, parameterized queries, Math, JSON
using (var tx = conn.BeginTransaction())
{
    using (var cmd = new SqliteCommand("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL, score REAL);", conn, tx))
    {
        cmd.ExecuteNonQuery();
    }

    using (var cmd = new SqliteCommand("INSERT INTO items (name, score) VALUES (@name, @score);", conn, tx))
    {
        cmd.Parameters.Add(new SqliteParameter("@name", "alpha"));
        cmd.Parameters.Add(new SqliteParameter("@score", 16.0));
        cmd.ExecuteNonQuery();
    }

    tx.Commit();
}

using (var cmd = new SqliteCommand("SELECT id, name, sqrt(score) AS root_score, json_object('k', name) AS payload FROM items;", conn))
using (var reader = cmd.ExecuteReader())
{
    if (!reader.Read())
    {
        throw new Exception("Expected 1 row in items table.");
    }

    string name = reader.GetString(1);
    double root = reader.GetDouble(2);
    string payload = reader.GetString(3);
    if (name != "alpha" || Math.Abs(root - 4.0) > 1e-9 || payload.IndexOf("alpha", StringComparison.Ordinal) < 0)
    {
        throw new Exception($"Unexpected query result: name={name}, root={root}, payload={payload}");
    }
}

// 4. Check FTS5 virtual table
using (var cmd = new SqliteCommand("CREATE VIRTUAL TABLE docs USING fts5(body); INSERT INTO docs VALUES ('hello microsoft data sqlite'); SELECT count(*) FROM docs WHERE docs MATCH 'sqlite';", conn))
{
    long hits = Convert.ToInt64(cmd.ExecuteScalar());
    if (hits != 1)
    {
        throw new Exception($"Expected 1 FTS5 hit, got {hits}.");
    }
}

// 5. Check RTree virtual table
using (var cmd = new SqliteCommand("CREATE VIRTUAL TABLE boxes USING rtree(id, minX, maxX, minY, maxY); INSERT INTO boxes VALUES (1, 0.0, 10.0, 0.0, 10.0); SELECT count(*) FROM boxes WHERE minX <= 5.0 AND maxX >= 5.0;", conn))
{
    long hits = Convert.ToInt64(cmd.ExecuteScalar());
    if (hits != 1)
    {
        throw new Exception($"Expected 1 RTree hit, got {hits}.");
    }
}

// 6. Check Geopoly virtual table
using (var cmd = new SqliteCommand("CREATE VIRTUAL TABLE geo USING geopoly; INSERT INTO geo(_shape) VALUES ('[[0,0],[10,0],[10,10],[0,10],[0,0]]'); SELECT count(*) FROM geo WHERE geopoly_contains_point(_shape, 5, 5);", conn))
{
    long hits = Convert.ToInt64(cmd.ExecuteScalar());
    if (hits != 1)
    {
        throw new Exception($"Expected 1 Geopoly hit, got {hits}.");
    }
}

// 7. Check Percentile extension
using (var cmd = new SqliteCommand("WITH t(x) AS (VALUES (10), (20), (30)) SELECT percentile(x, 50) FROM t;", conn))
{
    double p50 = Convert.ToDouble(cmd.ExecuteScalar());
    if (Math.Abs(p50 - 20.0) > 1e-9)
    {
        throw new Exception($"Expected percentile(50)=20.0, got {p50}.");
    }
}

// 8. Check dbstat virtual table
using (var cmd = new SqliteCommand("SELECT count(*) FROM dbstat;", conn))
{
    long rows = Convert.ToInt64(cmd.ExecuteScalar());
    if (rows < 1)
    {
        throw new Exception($"Expected >= 1 dbstat row, got {rows}.");
    }
}

Console.WriteLine("All Microsoft.Data.Sqlite tests PASSED!");

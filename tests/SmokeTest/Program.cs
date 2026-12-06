using System.Data;
using System.Data.SQLite;
using System.Runtime.InteropServices;

string? expectedVersion = args.Length > 0 && !string.IsNullOrWhiteSpace(args[0]) ? args[0].Trim() : null;

Console.WriteLine($"OS: {RuntimeInformation.OSDescription}");
Console.WriteLine($"Arch: {RuntimeInformation.ProcessArchitecture}");
Console.WriteLine($"Is64BitProcess: {Environment.Is64BitProcess}");
#if NET5_0_OR_GREATER
Console.WriteLine($"RID: {RuntimeInformation.RuntimeIdentifier}");
#endif

using var conn = new SQLiteConnection("Data Source=:memory:");
conn.Open();

// 1. Check SQLite version
string actualVersion;
using (var cmd = new SQLiteCommand("SELECT sqlite_version();", conn))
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
using (var cmd = new SQLiteCommand("PRAGMA compile_options;", conn))
using (var reader = cmd.ExecuteReader())
{
    while (reader.Read())
    {
        compileOptions.Add(reader.GetString(0));
    }
}

string[] requiredOptions =
[
    "ENABLE_COLUMN_METADATA",
    "ENABLE_FTS5",
    "ENABLE_RTREE",
    "ENABLE_MATH_FUNCTIONS",
    "ENABLE_SESSION",
];

foreach (var opt in requiredOptions)
{
    if (!compileOptions.Contains(opt))
    {
        throw new Exception($"Missing required compile option: {opt}");
    }
}
Console.WriteLine($"Verified {requiredOptions.Length} core compile options ({compileOptions.Count} total).");

// 3. Check CRUD, transactions, parameterized queries, and column metadata
using (var tx = conn.BeginTransaction())
{
    using (var cmd = new SQLiteCommand("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL, score REAL);", conn, tx))
    {
        cmd.ExecuteNonQuery();
    }

    using (var cmd = new SQLiteCommand("INSERT INTO items (name, score) VALUES (@name, @score);", conn, tx))
    {
        cmd.Parameters.AddWithValue("@name", "alpha");
        cmd.Parameters.AddWithValue("@score", 16.0);
        cmd.ExecuteNonQuery();
    }

    tx.Commit();
}

using (var cmd = new SQLiteCommand("SELECT id, name, sqrt(score) AS root_score, json_object('k', name) AS payload FROM items;", conn))
using (var reader = cmd.ExecuteReader(CommandBehavior.KeyInfo))
{
    var schema = reader.GetSchemaTable();
    if (schema is null || schema.Rows.Count != 4)
    {
        throw new Exception("GetSchemaTable returned unexpected schema.");
    }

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
using (var cmd = new SQLiteCommand("CREATE VIRTUAL TABLE docs USING fts5(body); INSERT INTO docs VALUES ('hello cross platform sqlite'); SELECT count(*) FROM docs WHERE docs MATCH 'sqlite';", conn))
{
    long hits = Convert.ToInt64(cmd.ExecuteScalar());
    if (hits != 1)
    {
        throw new Exception($"Expected 1 FTS5 hit, got {hits}.");
    }
}

// 5. Check RTree virtual table
using (var cmd = new SQLiteCommand("CREATE VIRTUAL TABLE boxes USING rtree(id, minX, maxX, minY, maxY); INSERT INTO boxes VALUES (1, 0.0, 10.0, 0.0, 10.0); SELECT count(*) FROM boxes WHERE minX <= 5.0 AND maxX >= 5.0;", conn))
{
    long hits = Convert.ToInt64(cmd.ExecuteScalar());
    if (hits != 1)
    {
        throw new Exception($"Expected 1 RTree hit, got {hits}.");
    }
}

Console.WriteLine("All SQLite smoke tests PASSED!");

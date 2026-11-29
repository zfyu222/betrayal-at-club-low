using System.Text.Json;
using Mono.Cecil;
using Mono.Cecil.Cil;

if (args.Length is not (2 or 3))
    throw new ArgumentException("Specify assembly and inventory output, or assembly, patch JSON and assembly output.");
using var assembly = AssemblyDefinition.ReadAssembly(args[0]);
if (args.Length == 3)
{
    var edits = JsonSerializer.Deserialize<Edit[]>(File.ReadAllText(args[1]))
        ?? throw new InvalidDataException("Missing string edits.");
    if (edits.Length == 0 || edits.Select(e => (e.token, e.offset)).Distinct().Count() != edits.Length)
        throw new InvalidDataException("String patch has missing or duplicate locations.");
    var methodNames = new Dictionary<int, string>();
    foreach (var edit in edits)
    {
        var method = (MethodDefinition)assembly.MainModule.LookupToken(edit.token);
        methodNames[edit.token] = method.FullName;
        var instruction = Find(method, edit.offset);
        if (!Equals(instruction.Operand, edit.source) || string.IsNullOrWhiteSpace(edit.translation))
            throw new InvalidDataException($"Source or translation mismatch at {edit.token}:{edit.offset}.");
        instruction.Operand = edit.translation;
    }
    if (File.Exists(args[2]))
        throw new IOException("Use a new assembly output path.");
    assembly.Write(args[2]);
    using var rebuilt = AssemblyDefinition.ReadAssembly(args[2]);
    var rebuiltMethods = rebuilt.MainModule.Types.SelectMany(Walk).SelectMany(t => t.Methods)
        .Where(m => methodNames.ContainsValue(m.FullName)).ToDictionary(m => m.FullName);
    foreach (var edit in edits)
        if (!Equals(Find(rebuiltMethods[methodNames[edit.token]], edit.offset).Operand, edit.translation))
            throw new InvalidDataException($"String round-trip error at {edit.token}:{edit.offset}.");
    Console.WriteLine($"{edits.Length} IL strings verified.");
    return;
}

var methods = assembly.MainModule.Types.SelectMany(Walk).SelectMany(type => type.Methods);
var records = methods.Where(method => method.HasBody).SelectMany(method =>
{
    var calls = method.Body.Instructions.Where(i => i.Operand is MethodReference)
        .Select(i => ((MethodReference)i.Operand).FullName).Distinct().ToArray();
    return method.Body.Instructions.Where(i => i.OpCode == OpCodes.Ldstr &&
        ((string)i.Operand).Any(c => c is >= 'A' and <= 'Z' or >= 'a' and <= 'z'))
        .Select(i => new { token = method.MetadataToken.ToInt32(), offset = i.Offset,
            method = method.FullName, source = (string)i.Operand, calls });
});
using var output = File.Create(args[1]);
JsonSerializer.Serialize(output, records);

static Instruction Find(MethodDefinition method, int offset) =>
    method.Body.Instructions.Single(i => i.Offset == offset && i.OpCode == OpCodes.Ldstr);

static IEnumerable<TypeDefinition> Walk(TypeDefinition type)
{
    yield return type;
    foreach (var nested in type.NestedTypes.SelectMany(Walk))
        yield return nested;
}

record Edit(int token, int offset, string source, string translation);


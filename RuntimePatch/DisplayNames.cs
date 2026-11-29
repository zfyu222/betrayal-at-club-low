using System.Text.Json;
using Mono.Cecil;
using Mono.Cecil.Cil;

using var assembly = AssemblyDefinition.ReadAssembly(args[0]);
var module = assembly.MainModule;
var methods = module.Types.SelectMany(Walk).SelectMany(t => t.Methods)
    .Where(m => m.HasBody).ToDictionary(m => m.FullName);
if (args.Length == 3 && args[1] == "--skill-title")
{
    if (File.Exists(args[2]))
        throw new IOException("Specify a new output file.");
    var skillLookup = module.GetType("ClubLowChineseDisplayNames").Methods.Single(m => m.Name == "Translate");
    var init = methods.Values.Single(m => m.DeclaringType.Name == "DiceDataManager2" && m.Name == "InitDice");
    var nameRead = init.Body.Instructions.Single(i =>
        i.Operand is MethodReference name && name.FullName == "System.String UnityEngine.Object::get_name()" &&
        i.Previous?.Operand is FieldReference skill && skill.Name == "governingSkill");
    var titlePrefix = nameRead.Previous.Previous.Previous.Previous.Previous;
    if (nameRead.Next.Operand is not MethodReference concat ||
        concat.FullName != "System.String System.String::Concat(System.String,System.String)" ||
        nameRead.Next.Next.Operand is not MethodReference setter || setter.Name != "set_text" ||
        titlePrefix.OpCode != OpCodes.Ldstr || !Equals(titlePrefix.Operand, "你的 "))
        throw new InvalidDataException("The display-only dice title changed.");
    titlePrefix.Operand = "你的";
    init.Body.GetILProcessor().InsertAfter(nameRead, Instruction.Create(OpCodes.Call, skillLookup));
    assembly.Write(args[2]);
    using var check = AssemblyDefinition.ReadAssembly(args[2]);
    var saved = check.MainModule.GetType("DiceDataManager2").Methods.Single(m => m.Name == "InitDice");
    if (!saved.Body.Instructions.Any(i => i.Operand is MethodReference call && call.FullName == skillLookup.FullName &&
        i.Previous.Operand is MethodReference original && original.Name == "get_name"))
        throw new InvalidDataException("The title lookup did not survive repack.");
    var loaded = System.Reflection.Assembly.LoadFile(Path.GetFullPath(args[2]));
    var lookup = loaded.GetType("ClubLowChineseDisplayNames", throwOnError: true)!.GetMethod("Translate")!;
    foreach (var key in new[] {"Wisdom", "Cooking", "Deception", "Music", "Observation", "Physique", "Wit", "ANY"})
        if (Equals(lookup.Invoke(null, [key]), key))
            throw new InvalidDataException("Missing reviewed skill name: " + key);
    Console.WriteLine("Verified existing skill translations at the dice-title render call.");
    return;
}
if (args.Length == 1)
{
    string[] classes = ["InfoPanel", "InfoPanelDiceFace", "ConditionsHUDMan", "CharacterSheetCondition",
        "ConditionRewardPreview", "RollPreviewPanel", "ActionButtonController", "UIConditionDisplayMessage",
        "UIItemDisplay", "CharacterSheetItem", "SelectionMan", "DispositionManager"];
    foreach (var method in methods.Values.Where(m => classes.Any(c =>
                 m.DeclaringType.FullName == c || m.DeclaringType.FullName.StartsWith(c + "/"))))
    {
        var reads = method.Body.Instructions.Where(i =>
            i.Operand is MemberReference member && member.Name is "get_name" or "FullName"
            or "fullName" or "sideName" or "diceID" or "get_skillName" or "characterName").ToArray();
        if (reads.Length == 0)
            continue;
        Console.WriteLine(method.FullName);
        foreach (var read in reads)
            Console.WriteLine($"  {read.Offset}: {read.Operand} => {read.Next}");
    }
    return;
}

if (args.Length is not (4 or 5) || File.Exists(args[^1]))
    throw new ArgumentException("Specify assembly, names, approved site list and new output.");
var output = args[^1];
var map = JsonSerializer.Deserialize<Dictionary<string, string>>(File.ReadAllText(args[1]))!;
var sites = JsonSerializer.Deserialize<Site[]>(File.ReadAllText(args[2]))!;
if (map.Count == 0 || sites.Length == 0 || sites.Select(s => (s.method, s.offset)).Distinct().Count() != sites.Length)
    throw new InvalidDataException("Missing names, sites or unique locations.");
var wrapper = CreateWrapper(module, map);
if (args.Length == 5)
{
    var edits = JsonSerializer.Deserialize<Literal[]>(File.ReadAllText(args[3]))!;
    if (edits.Length == 0 || edits.Select(e => (e.method, e.offset)).Distinct().Count() != edits.Length)
        throw new InvalidDataException("Literal sites must be unique.");
    foreach (var edit in edits)
    {
        var instruction = methods[edit.method].Body.Instructions.Single(i => i.Offset == edit.offset);
        if (instruction.OpCode != OpCodes.Ldstr || !Equals(instruction.Operand, edit.source))
            throw new InvalidDataException($"Reviewed text moved in {edit.method} at {edit.offset}.");
        if (string.IsNullOrWhiteSpace(edit.translation) &&
            (edit.method != "System.String UIConditionDisplayMessage::DurationCheck(System.Int32)" || edit.source != "s"))
            throw new InvalidDataException("Only the original English plural suffix may be removed.");
        instruction.Operand = edit.translation;
    }
}
var checkedSites = new Dictionary<string, (int Index, bool Translate)[]>();
foreach (var group in sites.GroupBy(site => site.method))
{
    var method = methods[group.Key];
    var code = method.Body.Instructions;
    var il = method.Body.GetILProcessor();
    var reads = group.Select(site =>
    {
        var instruction = code.Single(i => i.Offset == site.offset);
        if (instruction.Operand is not MemberReference member || member.FullName != site.member ||
            instruction.OpCode.Code is not (Code.Ldfld or Code.Call or Code.Callvirt))
            throw new InvalidDataException($"Display read changed: {site.method} at {site.offset}.");
        return (Instruction: instruction, Translate: site.translate);
    }).ToArray();
    foreach (var instruction in code)
        WidenBranch(instruction);
    foreach (var read in reads.Where(read => read.Translate))
        il.InsertAfter(read.Instruction, il.Create(OpCodes.Call, wrapper));
    checkedSites.Add(group.Key, reads.Select(read =>
        (code.IndexOf(read.Instruction.Next), read.Translate)).ToArray());
}
assembly.Write(output);
using var rebuilt = AssemblyDefinition.ReadAssembly(output);
var rebuiltMethods = rebuilt.MainModule.Types.SelectMany(Walk).SelectMany(t => t.Methods)
    .Where(m => m.HasBody).ToDictionary(m => m.FullName);
foreach (var (name, indices) in checkedSites)
    foreach (var (index, translateSite) in indices)
        if ((rebuiltMethods[name].Body.Instructions[index].Operand is MethodReference call &&
            call.FullName == wrapper.FullName) != translateSite)
            throw new InvalidDataException($"Display call did not survive repack: {name} at {index}.");
foreach (var (name, method) in methods)
{
    var before = method.Body.Instructions.Where(i => i.OpCode == OpCodes.Ldstr).Select(i => (string)i.Operand);
    var after = rebuiltMethods[name].Body.Instructions.Where(i => i.OpCode == OpCodes.Ldstr).Select(i => (string)i.Operand);
    if (!before.SequenceEqual(after))
        throw new InvalidDataException($"Existing string literals changed in {name}.");
}
var runtimeAssembly = System.Reflection.Assembly.LoadFile(Path.GetFullPath(output));
var translate = runtimeAssembly.GetType(wrapper.DeclaringType.FullName, throwOnError: true)!
    .GetMethod(wrapper.Name)!;
foreach (var (source, target) in map)
    if (!Equals(translate.Invoke(null, [source]), target))
        throw new InvalidDataException($"Name did not survive repack: {source}.");
if (translate.Invoke(null, [null]) is not null ||
    !Equals(translate.Invoke(null, ["__untranslated_custom_player_name__"]), "__untranslated_custom_player_name__"))
    throw new InvalidDataException("Unknown display names should pass through verbatim.");
Console.WriteLine($"Verified {sites.Count(s => s.translate)} display reads, {sites.Count(s => !s.translate)} protected reads and {map.Count} translations.");

static MethodDefinition CreateWrapper(ModuleDefinition module, Dictionary<string, string> map)
{
    var type = new TypeDefinition("", "ClubLowChineseDisplayNames",
        TypeAttributes.NotPublic | TypeAttributes.Abstract | TypeAttributes.Sealed, module.TypeSystem.Object);
    module.Types.Add(type);
    var method = new MethodDefinition("Translate", MethodAttributes.Public | MethodAttributes.Static,
        module.TypeSystem.String);
    method.Parameters.Add(new ParameterDefinition("source", ParameterAttributes.None, module.TypeSystem.String));
    type.Methods.Add(method);
    var equal = new MethodReference("op_Equality", module.TypeSystem.Boolean, module.TypeSystem.String);
    equal.Parameters.Add(new ParameterDefinition(module.TypeSystem.String));
    equal.Parameters.Add(new ParameterDefinition(module.TypeSystem.String));
    var il = method.Body.GetILProcessor();
    var next = il.Create(OpCodes.Ldarg_0);
    foreach (var (source, target) in map)
    {
        il.Append(next);
        next = il.Create(OpCodes.Ldarg_0);
        il.Emit(OpCodes.Ldstr, source);
        il.Emit(OpCodes.Call, equal);
        il.Emit(OpCodes.Brfalse_S, next);
        il.Emit(OpCodes.Ldstr, target);
        il.Emit(OpCodes.Ret);
    }
    il.Append(next);
    il.Emit(OpCodes.Ret);
    return method;
}

static void WidenBranch(Instruction instruction) => instruction.OpCode = instruction.OpCode.Code switch
{
    Code.Br_S => OpCodes.Br,
    Code.Brfalse_S => OpCodes.Brfalse,
    Code.Brtrue_S => OpCodes.Brtrue,
    Code.Beq_S => OpCodes.Beq,
    Code.Bge_S => OpCodes.Bge,
    Code.Bge_Un_S => OpCodes.Bge_Un,
    Code.Bgt_S => OpCodes.Bgt,
    Code.Bgt_Un_S => OpCodes.Bgt_Un,
    Code.Ble_S => OpCodes.Ble,
    Code.Ble_Un_S => OpCodes.Ble_Un,
    Code.Blt_S => OpCodes.Blt,
    Code.Blt_Un_S => OpCodes.Blt_Un,
    Code.Bne_Un_S => OpCodes.Bne_Un,
    Code.Leave_S => OpCodes.Leave,
    _ => instruction.OpCode,
};

static IEnumerable<TypeDefinition> Walk(TypeDefinition root)
{
    yield return root;
    foreach (var nested in root.NestedTypes.SelectMany(Walk))
        yield return nested;
}

record Site(string method, int offset, string member, bool translate);
record Literal(string method, int offset, string source, string translation);

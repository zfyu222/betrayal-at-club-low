using Mono.Cecil;
using Mono.Cecil.Cil;

if (args.Length != 3)
    throw new ArgumentException("Specify the original Managed directory, compiled helper, and output directory.");

string managed = Path.GetFullPath(args[0]);
string output = Path.GetFullPath(args[2]);
Directory.CreateDirectory(output);
using var helper = AssemblyDefinition.ReadAssembly(args[1]);
TypeDefinition fonts = helper.MainModule.GetType("ClubLowLocalization.ChineseFonts");
var addFallback = fonts.Methods.Single(m => m.Name == "AddFallback");
var fontForText = fonts.Methods.Single(m => m.Name == "FontForText");

using (var tmp = Read("Unity.TextMeshPro.dll"))
{
    var getter = tmp.MainModule.GetType("TMPro.TMP_Settings").Methods.Single(m => m.Name == "get_fallbackFontAssets");
    var ret = getter.Body.Instructions.Single(i => i.OpCode == OpCodes.Ret);
    var il = getter.Body.GetILProcessor();
    il.InsertBefore(ret, il.Create(OpCodes.Call, tmp.MainModule.ImportReference(addFallback)));
    tmp.Write(Path.Combine(output, "Unity.TextMeshPro.dll"));
}

using (var ui = Read("UnityEngine.UI.dll"))
{
    var type = ui.MainModule.GetType("UnityEngine.UI.Text");
    var getter = type.Methods.Single(m => m.Name == "get_font");
    var setter = type.Methods.Single(m => m.Name == "set_font");
    foreach (var method in type.Methods.Where(m => m.Name == "set_text" || m.Name == "OnEnable"))
    {
        var il = method.Body.GetILProcessor();
        var first = method.Body.Instructions[0];
        var instructions = new List<Instruction> { il.Create(OpCodes.Ldarg_0) };
        if (method.Name == "set_text")
            instructions.Add(il.Create(OpCodes.Ldarg_1));
        else
        {
            instructions.Add(il.Create(OpCodes.Ldarg_0));
            instructions.Add(il.Create(OpCodes.Ldfld, type.Fields.Single(f => f.Name == "m_Text")));
        }
        instructions.Add(il.Create(OpCodes.Ldarg_0));
        instructions.Add(il.Create(OpCodes.Call, getter));
        instructions.Add(il.Create(OpCodes.Call, ui.MainModule.ImportReference(fontForText)));
        instructions.Add(il.Create(OpCodes.Call, setter));
        foreach (var instruction in instructions)
            il.InsertBefore(first, instruction);
    }
    ui.Write(Path.Combine(output, "UnityEngine.UI.dll"));
}

File.Copy(args[1], Path.Combine(output, "ClubLowLocalization.dll"), true);
foreach (var name in new[] { "Unity.TextMeshPro.dll", "UnityEngine.UI.dll" })
{
    using var saved = AssemblyDefinition.ReadAssembly(Path.Combine(output, name));
    if (!saved.MainModule.AssemblyReferences.Any(reference => reference.Name == helper.Name.Name))
        throw new InvalidOperationException("Font helper reference missing from " + name);
}
return;

AssemblyDefinition Read(string name)
{
    var assembly = AssemblyDefinition.ReadAssembly(Path.Combine(managed, name));
    if (assembly.MainModule.AssemblyReferences.Any(reference => reference.Name == helper.Name.Name))
        throw new InvalidOperationException("Use an original unpatched " + name);
    return assembly;
}


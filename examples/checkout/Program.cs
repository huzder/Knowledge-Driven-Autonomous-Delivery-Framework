using System.Text.Json;

// Standalone demonstration product. Only the list of inputs crosses stdin.
if (args is not (["before"] or ["after"]))
{
    Console.Error.WriteLine("checkout before|after");
    return 2;
}

var cartTotals = JsonSerializer.Deserialize<int[]>(Console.In.ReadToEnd())!;
var answers = cartTotals.Select(value => new { value, actual = IsShippingFree(value, args[0]) });
Console.WriteLine(JsonSerializer.Serialize(answers));
return 0;

static bool IsShippingFree(int total, string release) =>
    release == "before" ? total >= 5000 : total >= 3000;

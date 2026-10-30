// Read-only use of metal2vulkan's public API; output remains in the private lab.
use metal2vulkan::library::Library;
fn main() {
    let path = std::env::args().nth(1).expect("input metallib");
    let bytes = std::fs::read(path).expect("read private input");
    let library = Library::parse(&bytes).expect("parse library");
    let functions: Vec<_> = library.functions().map(|f| {
        serde_json::json!({"name": f.name, "stage": format!("{:?}", f.stage),
                           "constants": f.constants})
    }).collect();
    println!("{}", serde_json::to_string_pretty(&functions).unwrap());
}

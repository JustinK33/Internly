import Foundation

#if SWIFT_PACKAGE
  @testable import Internly
  import Testing
  @Test func logoLookup() { verifyLogos() }
#else
  @main enum LogoRunner {
    static func main() {
      verifyLogos()
      print("Logo checks passed")
    }
  }
#endif

func verifyLogos() {
  precondition(Logos.query("Block (Square)") == "Block")
  precondition(Logos.query("Citadel / Citadel Securities") == "Citadel")
  precondition(Logos.file("DataDog") == Logos.file("Datadog"))
  precondition(Logos.domains[Logos.query("DataDog").key] == "datadoghq.com")
  let found = Data(
    #"[{"name":"Citizen","domain":"citizen.com"},{"name":"Citi","domain":"citi.com"}]"#.utf8)
  precondition(Logos.domain("Citi", in: found) == "citi.com")
  precondition(Logos.domain("Cit", in: found) == nil)
  let longName = Data(#"[{"name":"Anduril Industries","domain":"anduril.com"}]"#.utf8)
  precondition(Logos.domain("Anduril", in: longName) == "anduril.com")
  let both = Data(
    #"[{"name":"Samsung","domain":"samsung.net"},{"name":"Samsung Electronics","domain":"samsung.com"}]"#
      .utf8)
  precondition(Logos.domain("Samsung", in: both) == "samsung.com")
  precondition(Logos.domain("Citi", in: Data("oops".utf8)) == nil)
}

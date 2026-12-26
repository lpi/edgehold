// UNCOMPILED: written on Linux without Apple's SDK. Never built, never run on an iPhone.
import SwiftUI
import WebKit

@main
struct EdgeholdApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    @StateObject private var model = RecorderModel.shared

    var body: some Scene {
        WindowGroup {
            // The band test comes first and needs neither the web page nor Python: a problem there cannot block it.
            TabView {
                NavigationStack { BandScreen() }.tabItem { Label("Band test", systemImage: "waveform") }
                MainView().tabItem { Label("Runs", systemImage: "list.bullet") }
            }
            .environmentObject(model)
            .preferredColorScheme(.light)
        }
    }
}

final class AppDelegate: NSObject, UIApplicationDelegate {
    // Runs also when iOS starts the app in the background for Bluetooth, before any screen exists. The recorder must not depend on the screen.
    func application(_ application: UIApplication, didFinishLaunchingWithOptions options: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        RecorderModel.shared.resumeAfterLaunch()
        return true
    }
}

struct MainView: View {
    @EnvironmentObject private var model: RecorderModel
    @State private var settings = false
    @State private var shown = false  // the web page and Python are loaded when this tab is opened for the first time, not before

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 10) {
                Button(model.recording ? "Stop" : "Record") { model.recording ? model.stop() : model.start() }
                    .buttonStyle(BigButton(filled: !model.recording))
                if model.recording {
                    Button("Review") { model.review() }.buttonStyle(BigButton(filled: true))
                }
                Button("Sensors") { settings = true }.buttonStyle(BigButton(filled: false))
            }
            .padding(.horizontal, 14).padding(.vertical, 8)
            if !model.line.isEmpty {
                Text(model.line).font(.headline).foregroundColor(.black).frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.horizontal, 14).padding(.bottom, 8)
                    .accessibilityAddTraits(.updatesFrequently)
            }
            if shown { ReviewPage(page: model.page) } else { Spacer() }
        }
        .background(Color.white)
        .onAppear { shown = true }
        .sheet(isPresented: $settings) { SensorsView().environmentObject(model) }
    }
}

struct PageLog: View {
    @ObservedObject var page: ReviewPageModel
    var body: some View { Text(page.log.isEmpty ? "No messages" : page.log).font(.footnote.monospaced()).textSelection(.enabled) }
}

struct ReviewPage: UIViewRepresentable {
    let page: ReviewPageModel
    func makeUIView(context: Context) -> WKWebView { page.view }
    func updateUIView(_ v: WKWebView, context: Context) {}
}

struct BigButton: ButtonStyle {
    let filled: Bool
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.title3.bold()).lineLimit(1).minimumScaleFactor(0.7)
            .frame(maxWidth: .infinity, minHeight: 56)
            .foregroundColor(filled ? .white : .black)
            .background(RoundedRectangle(cornerRadius: 12).fill(filled ? Color.black : Color.white))
            .overlay(RoundedRectangle(cornerRadius: 12).stroke(Color.black, lineWidth: 2))
            .opacity(configuration.isPressed ? 0.7 : 1)
    }
}

struct SensorsView: View {
    @EnvironmentObject private var model: RecorderModel
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Toggle("Smart Band 10 on each boot", isOn: $model.wanted.bands)
                    Toggle("Self-built boot recorder", isOn: $model.wanted.boots)
                    Toggle("This phone's own motion sensor", isOn: $model.wanted.phone)
                    Toggle("Example recording, played back", isOn: $model.wanted.example).disabled(model.wanted.real)
                } header: { Text("What to record from") } footer: { Text("The example is drawn, not skied. It goes off when a real sensor is on, and is never one of your runs.") }
                Section("Sensors") {
                    if model.status.isEmpty { Text("Nothing connected yet") }
                    ForEach(model.status.keys.sorted(), id: \.self) { k in LabeledContent(k, value: model.status[k] ?? "") }
                }
                Section {
                    Button("I clipped a sensor on again") { model.mountChanged() }.disabled(!model.recording)
                } footer: { Text("Tap this whenever a sensor was taken off and put back. The app then learns its position anew.") }
                Section("Test") {
                    Button("Show the engine test page") { model.page.showTest(); dismiss() }
                    Button("Show the review page") { model.page.load(); dismiss() }
                    PageLog(page: model.page)
                }
            }
            .navigationTitle("Sensors")
            .toolbar { Button("Done") { dismiss() } }
        }
    }
}

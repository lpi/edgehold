// UNCOMPILED: written on Linux without Apple's SDK. Never built, never run on an iPhone.
import SwiftUI

/// The first milestone: one band, raw motion data, a report, files to share.
struct BandScreen: View {
    @EnvironmentObject private var model: RecorderModel
    @State private var bands = BandStore.bands
    @State private var chosen: UUID?
    @State private var side = "left"
    @State private var key = ""

    private static let keySteps = """
        The band made its key when you paired it in Mi Fitness. You need a Mac once to read it.
        1. On this phone: Files, Browse, On My iPhone, Mi Fitness, MHWCahe, the folder with a long number. Hold VirtualDevice_registerList, Compress.
        2. AirDrop the new .zip to the Mac.
        3. On the Mac, in the Edgehold folder: python3 ios/band_key.py, a space, then drag the .zip into the window and press Enter.
        4. Copy the 32 characters and paste them above. Delete the .zip on both.
        The key stays in this phone's Keychain. Pairing the band again makes a new one.
        """

    var body: some View {
        Form {
            Section {
                ForEach(bands) { b in
                    HStack {
                        Text(b.side == "left" ? "Left boot" : "Right boot").bold()
                        Spacer()
                        Text(b.name)
                    }
                    .swipeActions { Button("Remove", role: .destructive) { BandStore.remove(b); bands = BandStore.bands } }
                }
                if bands.isEmpty { Text("No band yet") }
            } header: { Text("Your bands") }

            Section {
                if model.nearby.isEmpty { Text("Looking for bands. Close Mi Fitness completely and keep the band next to the phone.") }
                ForEach(model.nearby) { d in
                    Button { chosen = d.id } label: { HStack { Text(d.name); Spacer(); if chosen == d.id { Image(systemName: "checkmark") } } }
                }
                Picker("Worn on", selection: $side) { Text("Left boot").tag("left"); Text("Right boot").tag("right") }.pickerStyle(.segmented)
                SecureField("Login key, 32 characters", text: $key).textInputAutocapitalization(.never).autocorrectionDisabled()
                Button("Save this band") {
                    guard let d = model.nearby.first(where: { $0.id == chosen }), let k = BandStore.parseKey(key) else { return }
                    BandStore.save(SavedBand(id: d.id, name: d.name, side: side), key: k)
                    key = ""; bands = BandStore.bands
                    model.wanted.bands = true
                }
                .disabled(chosen == nil || BandStore.parseKey(key) == nil)
            } header: { Text("Add a band") } footer: { Text(Self.keySteps) }

            Section {
                Button(model.recording ? "Stop" : "Start the test") {
                    if model.recording { model.stop() } else { model.wanted = .init(boots: false, phone: false, example: false, bands: true); model.start() }
                }
                .font(.title3.bold()).frame(minHeight: 56).disabled(bands.isEmpty)
                if !model.line.isEmpty { Text(model.line) }
                ForEach(model.reports.keys.sorted(), id: \.self) { k in
                    VStack(alignment: .leading) { Text(k).bold(); Text(model.reports[k] ?? "").font(.footnote.monospaced()).textSelection(.enabled) }
                }
            } header: { Text("Test") } footer: { Text("Ten minutes. Let the band lie still for one minute, turn it slowly about each axis, then knock it on the table a few times with a cloth round it. The recording begins about ten seconds after the line says Receiving.") }

            Section("Files") {
                let files = model.exportFiles()
                if files.isEmpty { Text("Nothing recorded yet") } else { ShareLink("Share \(files.count) files", items: files) }
            }
        }
        .navigationTitle("Band test")
        .onAppear { model.lookForBands(true) }
        .onDisappear { model.lookForBands(false) }
    }
}

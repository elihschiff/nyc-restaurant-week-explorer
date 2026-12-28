// Vision OCR with word boxes. Usage: ocr <list-file>, each line "<image>\t<output.json>".
// Boxes are fractions of the page, origin top-left.
import AppKit
import Foundation
import Vision

func recognize(_ path: String) -> [[String: Any]]? {
    guard let image = NSImage(contentsOfFile: path),
          let tiff = image.tiffRepresentation,
          let rep = NSBitmapImageRep(data: tiff),
          let cg = rep.cgImage else { return nil }
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = true
    request.recognitionLanguages = ["en-US"] // more languages make Vision drop spaces
    do { try VNImageRequestHandler(cgImage: cg, options: [:]).perform([request]) } catch { fputs("vision: \(error)\n", stderr); return nil }
    var lines: [[String: Any]] = []
    for observation in request.results ?? [] {
        guard let best = observation.topCandidates(1).first else { continue }
        let text = best.string
        var words: [[Any]] = []
        var index = text.startIndex
        while index < text.endIndex {
            while index < text.endIndex, text[index] == " " { index = text.index(after: index) }
            guard index < text.endIndex else { break }
            var end = index
            while end < text.endIndex, text[end] != " " { end = text.index(after: end) }
            let box = (try? best.boundingBox(for: index..<end))??.boundingBox ?? observation.boundingBox
            words.append([String(text[index..<end]), box.minX, 1 - box.maxY, box.maxX, 1 - box.minY])
            index = end
        }
        let b = observation.boundingBox
        lines.append(["text": text, "confidence": best.confidence, "words": words,
                      "box": [b.minX, 1 - b.maxY, b.maxX, 1 - b.minY]])
    }
    return lines
}

let jobs = ((try? String(contentsOfFile: CommandLine.arguments[1], encoding: .utf8)) ?? "")
    .split(separator: "\n").map { $0.split(separator: "\t").map(String.init) }.filter { $0.count == 2 }
for job in jobs {
    autoreleasepool {
        guard let lines = recognize(job[0]),
              let data = try? JSONSerialization.data(withJSONObject: ["lines": lines]) else {
            fputs("ocr failed: \(job[0])\n", stderr)
            return
        }
        try? data.write(to: URL(fileURLWithPath: job[1]), options: .atomic)
    }
}

// Framework 4.x WinRT bridge for local PNG recognition. No shell or file writes.
using System;
using System.IO;
using System.Text;
using System.Linq;
using System.Collections.Generic;
using System.Web.Script.Serialization;
using Windows.Graphics.Imaging;
using Windows.Globalization;
using Windows.Media.Ocr;
using Windows.Storage.Streams;

internal static class WinOcr {
    static T Get<T>(Windows.Foundation.IAsyncOperation<T> call) {
        while(call.Status==Windows.Foundation.AsyncStatus.Started) System.Threading.Thread.Sleep(5);
        return call.GetResults();
    }
    static int Main(string[] args) {
        try {
            using (var inBytes = new MemoryStream()) {
                Console.OpenStandardInput().CopyTo(inBytes);
                inBytes.Position=0;
                using (var stream = new InMemoryRandomAccessStream()) {
                    using(var writer = new DataWriter(stream.GetOutputStreamAt(0))) {
                        writer.WriteBytes(inBytes.ToArray());
                        var store=writer.StoreAsync();
                        while(store.Status==Windows.Foundation.AsyncStatus.Started) System.Threading.Thread.Sleep(5);
                        if(store.GetResults()!=inBytes.Length)throw new IOException("Incomplete bitmap stream");
                        writer.DetachStream();
                    }
                    stream.Seek(0);
                    var decoder=Get(BitmapDecoder.CreateAsync(BitmapDecoder.PngDecoderId, stream));
                    uint w=decoder.PixelWidth, h=decoder.PixelHeight;
                    double factor=Math.Min(1.0,(double)OcrEngine.MaxImageDimension/Math.Max(w,h));
                    var transform=new BitmapTransform {
                        ScaledWidth=(uint)Math.Max(1, Math.Floor(factor*w)),
                        ScaledHeight=(uint)Math.Max(1, Math.Floor(factor*h)),
                        InterpolationMode=BitmapInterpolationMode.Fant
                    };
                    string[] tags=OcrEngine.AvailableRecognizerLanguages.Select(z=>z.LanguageTag).ToArray();
                    if(tags.Length==0) throw new InvalidOperationException("No local Windows OCR language installed");
                    var tag=args.Length>0?args[0]:
                        (tags.FirstOrDefault(t=>t.StartsWith("zh-Hans",StringComparison.OrdinalIgnoreCase))
                         ?? tags.FirstOrDefault(t=>t.StartsWith("zh",StringComparison.OrdinalIgnoreCase))
                         ?? tags.FirstOrDefault(t=>t.StartsWith("en",StringComparison.OrdinalIgnoreCase))
                         ?? tags[0]);
                    var ocr=OcrEngine.TryCreateFromLanguage(new Language(tag));
                    if(ocr==null) throw new InvalidOperationException("Unavailable OCR language "+tag+"; installed "+string.Join(",",tags));
                    using (var pixels=Get(decoder.GetSoftwareBitmapAsync(BitmapPixelFormat.Bgra8,
                           BitmapAlphaMode.Ignore,transform,ExifOrientationMode.IgnoreExifOrientation,
                           ColorManagementMode.DoNotColorManage))) {
                        var result=Get(ocr.RecognizeAsync(pixels));
                        double sx=(double)w/pixels.PixelWidth, sy=(double)h/pixels.PixelHeight;
                        var lines=new List<object>();
                        foreach(var line in result.Lines) {
                            var words=new List<object>();
                            foreach(var word in line.Words) {
                                var r=word.BoundingRect;
                                words.Add(new { text=word.Text,bbox_px=new double[] {
                                    r.X*sx,r.Y*sy,(r.X+r.Width)*sx,(r.Y+r.Height)*sy }});
                            }
                            if(words.Count>0) lines.Add(new { text=line.Text,words=words });
                        }
                        var doc=new { language=ocr.RecognizerLanguage.LanguageTag,width=w,height=h,
                                      recognized_width=pixels.PixelWidth,recognized_height=pixels.PixelHeight,
                                      angle=result.TextAngle,lines=lines };
                        var json=new JavaScriptSerializer { MaxJsonLength=64*1024*1024 };
                        using(var writer=new StreamWriter(Console.OpenStandardOutput(),new UTF8Encoding(false)))
                            writer.Write(json.Serialize(doc));
                    }
                }
            }
            return 0;
        }
        catch(Exception ex) {
            using(var writer=new StreamWriter(Console.OpenStandardError(),new UTF8Encoding(false)))
                writer.Write(ex.ToString());
            return 2;
        }
    }
}

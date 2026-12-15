// 工书库 PDF 分块加载：强制 PDF.js 从第一个字节起用 Range，并主动并行预取，
// 消除慢网络下「一块请求等一块」的串行往返延迟。reader.html / viewer.html 共用。
//
// 关键：预取只下载并缓存 ArrayBuffer，绝不提前 onDataRange；
// 必须等 PDF.js 调用 requestDataRange(begin,end) 后，再把对应数据 onDataRange 给它，
// 否则 PDF.js 会丢弃「未请求就到达」的数据而永久等待。
(function(){
  const RANGE_CHUNK = 524288;   // 512KB：少一轮往返，弱网首屏更快
  const INIT_PREFETCH = 1;      // 首块就绪后只预取 1 块，降低小厂源站并发限流
  const SLIDE_AHEAD = 1;        // 只向前多取 1 块，避免滑窗滚雪球导致整份文件被拉完
  const MAX_CONCURRENCY = 3;    // 小厂源站对 6 并发容易 502，压到 3

  function fetchChunk(url, begin, end){
    return fetch(url, { headers: { 'Range': 'bytes=' + begin + '-' + (end - 1) } }).then(function(r){
      if(!r.ok && r.status !== 206) throw new Error('chunk ' + r.status);
      return r.arrayBuffer();
    });
  }

  function makeRangeTransport(pdfjsLib, url){
    return new Promise(function(resolve, reject){
      let T = null;
      const abortCtl = new AbortController();
      fetch(url, { headers: { 'Range': 'bytes=0-' + (RANGE_CHUNK - 1) }, signal: abortCtl.signal }).then(function(r){
        if(r.status === 200){
          // 服务器忽略 Range 直接返回整包：把这一份读下来交给 PDF.js，
          // 避免上层回退时再整包下载一次（Pages 上的普通 PDF 就是这种情况）。
          return r.arrayBuffer().then(function(ab){
            const err = new Error('no-range');
            err.code = 'NO_RANGE_FULL';
            err.buffer = ab;
            throw err;
          });
        }
        if(r.status !== 206){ reject(new Error('no-range')); return; }
        const cr = r.headers.get('Content-Range') || '';
        const m = /\/(\d+)\s*$/.exec(cr);
        const total = m ? parseInt(m[1], 10) : -1;
        if(total < 0){ reject(new Error('no-length')); return; }

        const tailStart = Math.floor((total - 1) / RANGE_CHUNK) * RANGE_CHUNK;
        const tailEnd = total;
        const inflight = { n: 0 };
        const dataCache = {};   // key=begin_end -> Promise(ArrayBuffer)，只下载、不投递
        let aheadEnd = 0;
        let queue = null;

        // 仅下载并缓存（不 onDataRange）
        let loadedBytes = 0;
        function reportProgress(){
          if(typeof window !== 'undefined' && typeof window.gskPdfProgress === 'function'){
            try { window.gskPdfProgress(loadedBytes, total); } catch(e){}
          }
        }
        function downloadBlock(begin, end){
          const key = begin + '_' + end;
          if(dataCache[key]) return dataCache[key];
          inflight.n++;
          const p = fetchChunk(url, begin, end).then(function(ab){
            inflight.n--;
            loadedBytes += (ab.byteLength || 0);
            reportProgress();
            return ab;
          }).catch(function(e){
            inflight.n--;
            // 源站偶发 502/超时：退避后再试一次，避免整份 PDF 因一个块失败
            return new Promise(function(res){setTimeout(res,400);}).then(function(){return fetchChunk(url, begin, end);}).catch(function(e2){
              throw e2;
            });
          });
          dataCache[key] = p;
          // 失败的块不能永久留在缓存里，否则 PDF.js 后续再请求同一块
          // 会一直拿到 rejected Promise，整份文档就卡死/退化成全量扫描。
          p.catch(function(){ if(dataCache[key]===p) delete dataCache[key]; });
          return p;
        }

        // 并行预取 [fromBegin, untilBegin)
        function prefetchRange(fromBegin, untilBegin){
          let b = fromBegin;
          function pump(){
            while(b < untilBegin && inflight.n < MAX_CONCURRENCY){
              const begin = b;
              const end = Math.min(begin + RANGE_CHUNK, total);
              b = end;
              const key = begin + '_' + end;
              if(!dataCache[key]) downloadBlock(begin, end).catch(function(){});
            }
            if(b < untilBegin){ setTimeout(pump, 150); }
          }
          pump();
        }

        r.arrayBuffer().then(function(ab){
          const initial = new Uint8Array(ab);
          T = new pdfjsLib.PDFDataRangeTransport(total, initial);

          // 预取末块（XRef）
          if(tailStart > RANGE_CHUNK){
            downloadBlock(tailStart, tailEnd).catch(function(){});
          }
          // 前向并行预取
          aheadEnd = Math.min(RANGE_CHUNK * (1 + INIT_PREFETCH), tailStart > RANGE_CHUNK ? tailStart : total);
          prefetchRange(RANGE_CHUNK, aheadEnd);

          // PDF.js 真正请求某块时：确保已下载，然后把数据投递（仅投递它请求的范围）
          T.requestDataRange = function(begin, end){
            const key = begin + '_' + end;
            if(!dataCache[key]) downloadBlock(begin, end);
            // 滑动窗口：顺手预取后续块
            const wantEnd = Math.min(end + RANGE_CHUNK * SLIDE_AHEAD, total);
            if(wantEnd > aheadEnd){
              prefetchRange(aheadEnd, wantEnd);
              aheadEnd = wantEnd;
            }
            dataCache[key].then(function(data){
              try { T.onDataRange(begin, new Uint8Array(data)); } catch(e){}
            }).catch(function(e){
              if(T.onError){ try { T.onError(e); } catch(_){} }
            });
          };
          T.abort = function(){ try { abortCtl.abort(); } catch(e){} };
          T.transportReady();
          resolve(T);
        }).catch(reject);
      }).catch(reject);
    });
  }

  // 统一加载入口：优先 Range 传输，服务器不支持时回退普通 url 模式。
  async function getPdfTask(pdfjsLib, url, extra){
    const base = Object.assign({
      cMapUrl: 'vendor/cmaps/',
      cMapPacked: true,
      isEvalSupported: false,
      disableAutoFetch: true,   // 只取当前页需要的分块，不后台拉整份文件
      disableStream: false,
      rangeChunkSize: RANGE_CHUNK
    }, extra || {});
    let transport = null;
    try { transport = await makeRangeTransport(pdfjsLib, url); } catch(e){
      // 服务器返回整包：复用已经下载的 buffer，不再重复请求
      if (e && e.code === 'NO_RANGE_FULL' && e.buffer) {
        return pdfjsLib.getDocument(Object.assign({ data: new Uint8Array(e.buffer) }, base));
      }
      // 源站直接拒绝（5xx/403）时，没必要再用整份 URL 重试一次，否则要白等十几秒
      const m = String(e && e.message || e);
      if (/chunk (4\d\d|5\d\d)|no-range/.test(m)) {
        const err = new Error('PROXY_REJECT:' + m);
        err.code = 'PROXY_REJECT';
        throw err;
      }
      transport = null;
    }
    if(transport){
      return pdfjsLib.getDocument(Object.assign({ range: transport }, base));
    }
    return pdfjsLib.getDocument(Object.assign({ url: url, disableRange: false }, base));
  }

  window.GskRange = { RANGE_CHUNK: RANGE_CHUNK, makeRangeTransport: makeRangeTransport, getPdfTask: getPdfTask };
})();

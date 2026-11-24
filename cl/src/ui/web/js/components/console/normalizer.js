// Helper chuẩn hóa object file đính kèm thành GatewayAttachment đúng Schema Python
function buildGatewayAttachment(fileObj) {
  if (!fileObj) return null;

  const assetId = fileObj.asset_id || null;
  const legacyPath = fileObj.path || fileObj.uri || null;
  const filename = fileObj.filename || (legacyPath ? legacyPath.split(/[\\/]/).pop() : 'Attachment');
  const canonicalUri = assetId ? `asset://${assetId}` : legacyPath;
  const isCanonicalAsset = Boolean(assetId);

  return {
    id: fileObj.id || null,
    asset_id: assetId,
    filename,
    mime_type: fileObj.mime_type || fileObj.type || 'application/octet-stream',
    size: fileObj.size ?? fileObj.size_bytes ?? 0,
    extension: fileObj.extension || (filename.includes('.') ? filename.split('.').pop() : null),
    uri: canonicalUri,
    base64_data: isCanonicalAsset
      ? null
      : (fileObj.b64_data || fileObj.base64_data || fileObj.content || null),
    provider_file_id: isCanonicalAsset ? null : (fileObj.provider_file_id || null),
    source: isCanonicalAsset
      ? 'asset'
      : (fileObj.source || (legacyPath ? 'local' : (fileObj.b64_data || fileObj.base64_data) ? 'base64' : 'local'))
  };
}

// Helper phân loại và chuyển đổi từng phần tử thành MessageContentPart chuẩn
function processContentPart(item, rootMetadata = {}) {
  if (!item) return null;

  // 1. Chuỗi thuần túy -> Text Part
  if (typeof item === 'string') {
    return item.trim() ? { type: 'text', text: item } : null;
  }

  if (typeof item !== 'object') return null;

  const citations = item.citations || item.metadata?.citations || rootMetadata?.citations || null;
  const metadata = { ...(item.metadata || {}), ...(citations ? { citations } : {}) };
  const rawType = (item.type || '').toLowerCase();

  // 2. Dynamic Type Mapping theo MessageContentType Enum

  // Block suy nghĩ (THINKING / THOUGHT)
  if (rawType === 'thinking' || rawType === 'thought' || item.thinking || item.thought) {
    return {
      type: 'thinking',
      text: item.text || item.thinking || item.thought || (typeof item.data === 'string' ? item.data : ''),
      ...(Object.keys(metadata).length ? { metadata } : {})
    };
  }

  // Block văn bản (TEXT)
  if (rawType === 'text' || typeof item.text === 'string') {
    const textVal = item.text || (typeof item.data === 'string' ? item.data : item.content);
    if (!textVal) return null;
    return {
      type: 'text',
      text: textVal,
      ...(Object.keys(metadata).length ? { metadata } : {})
    };
  }

  // Block hình ảnh (IMAGE)
  if (rawType === 'image' || item.mime_type?.startsWith('image/')) {
    return {
      type: 'image',
      data: {
        attachment: buildGatewayAttachment(item.data?.attachment || item.attachment || item),
        detail: item.detail || 'auto'
      }
    };
  }

  // Block âm thanh (AUDIO)
  if (rawType === 'audio' || item.mime_type?.startsWith('audio/')) {
    return {
      type: 'audio',
      data: {
        attachment: buildGatewayAttachment(item.data?.attachment || item.attachment || item)
      }
    };
  }

  // Block video (VIDEO)
  if (rawType === 'video' || item.mime_type?.startsWith('video/')) {
    return {
      type: 'video',
      data: {
        attachment: buildGatewayAttachment(item.data?.attachment || item.attachment || item)
      }
    };
  }

  // Block liên kết URL (URL)
  if (rawType === 'url' || item.url) {
    return {
      type: 'url',
      data: {
        url: item.url || item.data?.url,
        crawl: item.crawl ?? true,
        title: item.title || null
      }
    };
  }

  // Block tài liệu / tệp tin (FILE / DOCUMENT / ATTACHMENT)
  if (rawType === 'file' || rawType === 'document' || rawType === 'attachment' || item.filename || item.mime_type) {
    return {
      type: 'file',
      data: {
        attachment: buildGatewayAttachment(item.data?.attachment || item.attachment || item)
      }
    };
  }

  // Kết quả Tool (TOOL_RESULT)
  if (rawType === 'tool_result') {
    return {
      type: 'tool_result',
      text: typeof item.content === 'string' ? item.content : JSON.stringify(item.content || item.data || '')
    };
  }

  // Fallback nếu có thuộc tính data là string
  if (item.data && typeof item.data === 'string') {
    return { type: 'text', text: item.data };
  }

  return null;
}

export function normalizeToContentParts(data) {
  if (!data) return [];

  const parts = [];

  const payload = data.data || {};

  if (typeof data.text === 'string' && data.text.trim()) {
    parts.push({
      type: 'text',
      text: data.text,
    });
  }

  if (typeof payload.text === 'string' && payload.text.trim()) {
    parts.push({
      type: 'text',
      text: payload.text,
    });
  }

  if (Array.isArray(payload.files)) {
    payload.files.forEach((file) => {
      const attachment = buildGatewayAttachment(file);

      if (attachment) {
        parts.push({
          type: 'file',
          data: { attachment },
        });
      }
    });
  }
  
  // The server's existing stream metadata carries canonical media, never
  // a raw provider attachment. Text metadata mirrors delta.content except
  // for a complete post-commit structured projection.
  const mediaTypes = new Set(['image', 'audio', 'video', 'file']);
  const streamParts = payload.metadata?.content_parts;
  if (Array.isArray(streamParts) && streamParts.some(p => mediaTypes.has(p?.type))) {
    const valid = streamParts.every(p => {
      if (!p || typeof p !== 'object') return false;
      if (!mediaTypes.has(p.type)) return ['text', 'thinking', 'url'].includes(p.type);
      const a = p.data?.attachment || (p.type === 'file' ? p.data : null);
      return a?.source === 'asset' && typeof a.asset_id === 'string' && !!a.asset_id &&
        a.uri === 'asset://' + a.asset_id &&
        !a.base64_data && !a.bytes_data && !a.provider_file_id;
    });
    if (valid) {
      const normalized = streamParts.map(p => processContentPart(
        p.type === 'file' && !p.data?.attachment
          ? {...p, data: {attachment: p.data}} : p, payload.metadata
      )).filter(Boolean);
      const delta = payload.choices?.[0]?.delta?.content || '';
      const mirrored = normalized.filter(p => p.type === 'text').map(p => p.text).join('');
      if (!delta || !mirrored || delta === mirrored) {
        if (delta && !mirrored) parts.push({type: 'text', text: delta});
        parts.push(...normalized);
      }
    }
  }

  const innerData = data.data?.response?.choices?.[0]?.message;
  if (innerData) {
    if (Array.isArray(innerData.content)) {
      innerData.content.forEach(item => {
        const part = processContentPart(item, innerData.metadata);
        if (part) parts.push(part);
      });
    } else if (typeof innerData.content === 'string' || typeof innerData.text === 'string' || innerData.thought) {
      const part = processContentPart(innerData, innerData.metadata);
      if (part) parts.push(part);
    }
  }


  return parts;
}
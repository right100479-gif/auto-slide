/*!
 * AI Praise Master Pro v8.0 — 무대 화면 렌더러
 * 라이브 화면 · 미리보기 · 프로젝터 창이 같은 렌더러를 씁니다.
 * (배경 영상은 같은 배경이 유지되는 동안 <video> 요소를 다시 만들지 않아 끊기지 않습니다.)
 */
(function (root) {
    'use strict';

    function el(tag, cls) {
        var node = root.document.createElement(tag);
        if (cls) node.className = cls;
        return node;
    }

    function esc(value) {
        return String(value == null ? '' : value).replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }

    function cssVarsFromStyle(style) {
        var s = style || {};
        return {
            '--v8-fs': String(s.fontSize || 56),
            '--v8-ts': String(s.titleSize || 22),
            '--v8-lh': String(s.lineHeight || 1.32),
            '--v8-fw': String(s.fontWeight || 800),
            '--v8-color': s.color || '#ffffff',
            '--v8-px': String(s.posX == null ? 50 : s.posX),
            '--v8-py': String(s.posY == null ? 52 : s.posY),
            '--v8-mw': String(s.maxWidth == null ? 86 : s.maxWidth),
            '--v8-align': s.align || 'center',
            '--v8-ow': String(s.outlineWidth == null ? 4 : s.outlineWidth),
            '--v8-oc': s.outlineColor || '#000000',
            '--v8-blur': s.shadow === false ? '0' : String(s.shadowBlur == null ? 14 : s.shadowBlur),
            '--v8-sc': s.shadowColor || '#000000',
            '--v8-shadow': s.shadow ? '1' : '0',
            '--v8-fam': s.fontFamily || "'Pretendard', 'Noto Sans KR', 'Malgun Gothic', sans-serif"
        };
    }

    function setStyleVar(node, key, value) {
        if (!node || !node.style) return;
        if (typeof node.style.setProperty === 'function') node.style.setProperty(key, value);
        else node.style[key] = value;
    }

    function applyCssVars(node, vars) {
        Object.keys(vars).forEach(function (k) { setStyleVar(node, k, vars[k]); });
    }

    function makeStageDom(container) {
        container.innerHTML = '';
        var stage = el('div', 'v8-stage');
        stage.setAttribute('data-mode', 'slide');
        var bgLayer = el('div', 'v8-bg-layer');
        var contentLayer = el('div', 'v8-content-layer');
        var title = el('div', 'v8-title');
        var imageWrap = el('div', 'v8-image-wrap');
        var textBlock = el('div', 'v8-textblock');
        var textInner = el('div', 'v8-text');
        textBlock.appendChild(textInner);
        contentLayer.appendChild(title);
        contentLayer.appendChild(imageWrap);
        contentLayer.appendChild(textBlock);
        var logo = el('img', 'v8-logo');
        logo.alt = '';
        var macroLayer = el('div', 'v8-macro-layer');
        var countdownBox = el('div', 'v8-countdown');
        var cdLabel = el('div', 'v8-cd-label');
        var cdTime = el('div', 'v8-cd-time');
        var cdMsg = el('div', 'v8-cd-msg');
        countdownBox.appendChild(cdLabel); countdownBox.appendChild(cdTime); countdownBox.appendChild(cdMsg);
        var logoBox = el('div', 'v8-logoscreen');
        macroLayer.appendChild(countdownBox);
        macroLayer.appendChild(logoBox);
        stage.appendChild(bgLayer);
        stage.appendChild(contentLayer);
        stage.appendChild(logo);
        stage.appendChild(macroLayer);
        container.appendChild(stage);
        return {
            container: container, stage: stage, bgLayer: bgLayer, contentLayer: contentLayer, title: title,
            imageWrap: imageWrap, textBlock: textBlock, textInner: textInner, logo: logo,
            macroLayer: macroLayer, countdownBox: countdownBox, cdLabel: cdLabel, cdTime: cdTime, cdMsg: cdMsg,
            logoBox: logoBox, _bgKey: null, _bgVideo: null, _lastSlideKey: null
        };
    }

    function setBg(dom, bg) {
        bg = bg || {};
        var kind = bg.kind || 'gradient';
        var key = [kind, bg.src || '', bg.color1 || '', bg.color2 || '', bg.angle || 0].join('|');
        if (dom._bgKey === key) return;
        dom._bgKey = key;
        dom._bgVideo = null;
        dom.bgLayer.innerHTML = '';
        if (kind === 'video' && bg.src) {
            var video = el('video', 'v8-bg-media');
            video.src = bg.src;
            video.autoplay = true; video.loop = true; video.muted = true;
            video.setAttribute('muted', ''); video.setAttribute('playsinline', ''); video.setAttribute('webkit-playsinline', '');
            video.playsInline = true;
            video.preload = 'auto';
            dom.bgLayer.appendChild(video);
            dom._bgVideo = video;
            try {
                var p = video.play();
                if (p && typeof p.catch === 'function') p.catch(function () {});
            } catch (e) {}
        } else if (kind === 'image' && bg.src) {
            var img = el('img', 'v8-bg-media');
            img.src = bg.src; img.alt = '';
            dom.bgLayer.appendChild(img);
        } else if (kind === 'color') {
            dom.bgLayer.style.background = bg.color1 || '#000000';
        } else if (kind === 'gradient') {
            dom.bgLayer.style.background = 'linear-gradient(' + (Number(bg.angle) || 180) + 'deg, ' + (bg.color1 || '#0b1220') + ', ' + (bg.color2 || '#05070c') + ')';
        } else {
            dom.bgLayer.style.background = '#000000';
        }
    }

    function updateStageDom(dom, model) {
        if (!model) return;
        var stage = dom.stage;
        var mode = model.mode || 'slide';
        var slide = model.slide || null;
        var style = model.style || {};
        stage.setAttribute('data-mode', mode);
        applyCssVars(stage, cssVarsFromStyle(style));

        // --- 배경 ---
        setBg(dom, model.bg || {});
        dom.bgLayer.style.display = (mode === 'slide') ? '' : 'none';

        // --- 내용 ---
        var isImageSlide = !!(slide && !slide.isManual && slide.fileUrl && slide.kind !== 'bible');
        var hasText = !!(slide && slide.rawText);
        var showSlideContent = (mode === 'slide') && !model.clear;
        dom.contentLayer.style.display = showSlideContent ? '' : 'none';
        if (showSlideContent) {
            var clear = !!model.clear;
            dom.textBlock.style.display = (!clear && hasText && !isImageSlide) ? '' : 'none';
            dom.imageWrap.style.display = (!clear && isImageSlide) ? '' : 'none';
            dom.title.style.display = (clear || !style.showTitle || !slide) ? 'none' : '';
            if (!clear && slide) {
                var titleParts = [];
                if (slide.songTitle) titleParts.push(slide.songTitle);
                if (slide.verseLabel) titleParts.push(slide.verseLabel);
                dom.title.textContent = titleParts.join(' · ');
            }
            if (!clear && hasText && !isImageSlide) {
                var slideKey = (slide.songTitle || '') + '|' + (slide.verseLabel || '') + '|' + slide.rawText;
                if (dom._lastSlideKey !== slideKey) {
                    dom._lastSlideKey = slideKey;
                    var lines = String(slide.rawText).split(/\r?\n/).filter(function (l) { return l.trim() !== ''; });
                    dom.textInner.innerHTML = lines.map(function (line) { return '<div class="v8-line">' + esc(line) + '</div>'; }).join('');
                }
            }
            if (!clear && isImageSlide) {
                var curImg = dom.imageWrap.querySelector('img');
                if (!curImg) { curImg = el('img', 'v8-slide-img'); curImg.alt = ''; dom.imageWrap.appendChild(curImg); }
                if (curImg.getAttribute('src') !== slide.fileUrl) curImg.src = slide.fileUrl;
            }
        }

        // --- 로고 ---
        var logo = model.logo || {};
        var hasLogo = !!(logo.enabled && logo.src);
        if (mode === 'slide' && hasLogo) {
            dom.logo.style.display = '';
            if (dom.logo.getAttribute('src') !== logo.src) dom.logo.src = logo.src;
            dom.logo.className = 'v8-logo pos-' + (logo.pos || 'top-right');
            setStyleVar(dom.logo, '--v8-logo-size', String(logo.size || 110));
            setStyleVar(dom.logo, '--v8-logo-opacity', String(logo.opacity == null ? 0.9 : logo.opacity));
        } else {
            dom.logo.style.display = 'none';
        }

        // --- 매크로(카운트다운 · 로고 화면) ---
        dom.countdownBox.style.display = (mode === 'countdown') ? 'flex' : 'none';
        dom.logoBox.style.display = (mode === 'logo') ? 'flex' : 'none';
        if (mode === 'countdown') {
            var cd = model.countdown || {};
            if (cd.zero) {
                dom.cdLabel.textContent = '';
                dom.cdTime.textContent = '';
                dom.cdTime.style.display = 'none';
                dom.cdMsg.textContent = cd.message || '예배를 시작합니다';
                dom.cdMsg.style.display = '';
            } else {
                dom.cdLabel.textContent = cd.message || '예배 시작까지';
                dom.cdTime.textContent = cd.label || '00:00';
                dom.cdTime.style.display = '';
                dom.cdMsg.textContent = '';
                dom.cdMsg.style.display = 'none';
            }
        }
        if (mode === 'logo') {
            if (hasLogo && dom.logoBox.getAttribute('data-src') !== logo.src) {
                dom.logoBox.innerHTML = '';
                var big = el('img', 'v8-logoscreen-img');
                big.src = logo.src; big.alt = '';
                dom.logoBox.appendChild(big);
                dom.logoBox.setAttribute('data-src', logo.src);
            } else if (!hasLogo) {
                dom.logoBox.innerHTML = '<div class="v8-logoscreen-empty">로고 이미지를 설정해 주세요</div>';
            }
        }
    }

    /** 컨테이너에 무대 화면을 만들고 update(model) 함수를 돌려줍니다. */
    function mountStage(container) {
        var dom = makeStageDom(container);
        return {
            dom: dom,
            update: function (model) { updateStageDom(dom, model); return dom; }
        };
    }

    root.AutoSlideV8Render = {
        mountStage: mountStage,
        updateStageDom: updateStageDom,
        applyCssVars: applyCssVars,
        cssVarsFromStyle: cssVarsFromStyle,
        escapeHtml: esc
    };
})(typeof window !== 'undefined' ? window : globalThis);

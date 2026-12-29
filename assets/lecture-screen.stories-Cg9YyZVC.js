import{j as e,u as ve,r as O}from"./iframe-BNYlI8oC.js";import{B as P}from"./button-CRepFwrF.js";import{u as Z}from"./messages-DSML--kh.js";import{g as _e}from"./content-locale-9khfdY9a.js";import{T as De}from"./quizStore-dgwc2W2T.js";import{B as je}from"./badge-D3IRjLuj.js";import{c as Te}from"./createLucideIcon-D0XBj_pR.js";import"./api-context-D0LjCZhv.js";import"./recordingStore-DpUpqJZw.js";import{f as Ce}from"./date-BhNs-JFq.js";import"./instructorQuestionCoachmarkStore-Bt1nPyQb.js";import"./platform-D5PZxSmd.js";import"./chat-markdown-BC3t0y4G.js";import"./prompt-input-BfJkIoaW.js";import{C as Ae}from"./chat-history-list-DHJhVLZL.js";import{C as ze,m as Y}from"./material-grid-columns-DhtXqk-C.js";import"./react-error-boundary-BSR83dWF.js";import"./api-BY3xYMeM.js";import{L as Be}from"./lecture-material-section-DZyrEdBZ.js";import{A as Ne}from"./AppLayout-IC9BVt5u.js";import"./index-BJY5S4RU.js";import{S as Ie}from"./SidebarContent-pVpxKq48.js";import"./themeStore-B-rksPVZ.js";import{m as Me}from"./material-card-story-data-BPvxXGXO.js";import{m as Le}from"./mock-sidebar-data-BfMJ11dv.js";import"./preload-helper-PPVm8Dsz.js";import"./index-zzvwn3tL.js";import"./index-BP1BFjtu.js";import"./bundle-mjs-Bbg69IUi.js";import"./utils-XXeCU7TR.js";import"./index-BmWzv9he.js";import"./index-vnhH9lRl.js";import"./index-D5sgqM1n.js";import"./index-DXiSNna3.js";import"./middleware-3xuusGPK.js";import"./utils-DFkqoX9a.js";import"./check-_Uai12qU.js";import"./copy-CanhmZhM.js";import"./button-BVvUTzsM.js";import"./popover-C7ZIRFmp.js";import"./index-BLtK_-Nj.js";import"./index-BmP8by87.js";import"./index-CIlQJzd3.js";import"./index-uMFyIm90.js";import"./search--Rq0FuKo.js";import"./file-text-CTdf8T99.js";import"./x-BZqzzUko.js";import"./editable-chat-list-CcFpJD7n.js";import"./dropdown-menu-_F3CIrZ9.js";import"./index-BNGhZsQ1.js";import"./chevron-right-DrH_K7e7.js";import"./dialog-kcVcnpe-.js";import"./index-C8r8Vfi4.js";import"./chat-suggestion-Dk2Grz6K.js";import"./arrow-up-BvYnVEFF.js";import"./index-hNU1DSyb.js";import"./material-list-card-DMR9KH3u.js";import"./external-link-Hvkf4CIN.js";import"./tooltip-C3oPK0NT.js";import"./circle-alert-DOFBzfLo.js";import"./loader-circle-BWtNlr2c.js";import"./download-C_6VDGRz.js";import"./overlay-panel-COcG9u62.js";import"./useMediaQuery-CjYYbMlN.js";import"./book-open-CAlUOCrF.js";import"./index-BRaA3cZ6.js";import"./plus-CyuYGZXZ.js";import"./circle-user-CRT45wx3.js";import"./chevron-down-CgAoRXO3.js";import"./settings-CRn4w_Gb.js";import"./sun-CfYOOx-B.js";import"./log-out-BQWldhal.js";import"./circle-check-DOZ8MWyU.js";import"./clock-BOwrmCDE.js";const Pe=[["path",{d:"M9 9.003a1 1 0 0 1 1.517-.859l4.997 2.997a1 1 0 0 1 0 1.718l-4.997 2.997A1 1 0 0 1 9 14.996z",key:"kmsa83"}],["circle",{cx:"12",cy:"12",r:"10",key:"1mglay"}]],W=Te("circle-play",Pe);function Qe({duration:a,onOpen:r}){const o=Z(),m=Math.max(1,Math.round(a/60));return e.jsx("section",{"aria-label":o("recording_card_title"),className:"rounded-xl border border-border bg-card/80 p-4 backdrop-blur-sm",children:e.jsxs("div",{className:"flex flex-wrap items-start justify-between gap-3",children:[e.jsxs("div",{className:"space-y-1",children:[e.jsxs("div",{className:"flex items-center gap-2",children:[e.jsx(W,{className:"size-4 text-primary shrink-0"}),e.jsx("h2",{className:"text-base font-semibold text-foreground",children:o("recording_card_title")}),e.jsx(je,{variant:"secondary",children:o("recording_duration_minutes",{minutes:m})})]}),e.jsx("p",{className:"text-sm text-secondary-foreground",children:o("recording_card_description")})]}),e.jsxs(P,{size:"sm",onClick:r,className:"shrink-0",children:[e.jsx(W,{className:"size-4"}),o("recording_card_open")]})]})})}function H({title:a,titleLocale:r,materials:o,recordingSummary:m,onRecordingClick:N,quizSummary:t,quizSessions:U=[],isQuizAvailable:q,isQuizDisabled:G,placeholder:V,promptSuggestions:K=[],attachedContexts:J=[],availableContexts:X=[],chats:ee=[],onAttachContext:te,onDetachContext:ae,onMaterialClick:re,onLinkMaterialClick:se,onThumbnailError:oe,materialCardLayout:ne,downloadStates:ie,downloadErrorReasons:le,archiveDownload:ce,onDownloadMaterials:de,onDownloadAllMaterials:me,onQuizClick:E,onSessionClick:pe,onSubmit:ue,onPromptSuggestionClick:ge,onChatClick:he,onRenameChat:xe}){const s=Z(),be=V??s("lecture_prompt_placeholder"),ye=ve(i=>i.locale),fe=t!=null&&t.bestTotal>0?Math.round(t.bestScore/t.bestTotal*100):null,L=G===!0,ke=!L&&(t==null||t.attemptCount===0)&&q===!1;return e.jsxs("div",{className:"relative flex h-full flex-col items-center overflow-y-auto px-6",children:[e.jsx("div",{className:"shrink-0 basis-[8vh] lg:basis-[20vh]"}),e.jsxs("div",{className:"relative z-10 mx-auto w-full max-w-2xl space-y-8 sm:max-w-3xl",children:[e.jsxs("div",{className:"space-y-1 text-center",children:[e.jsx("p",{className:"text-xs font-medium text-muted-foreground",children:s("lecture_label")}),e.jsx("h1",{className:"text-2xl font-medium tracking-tight text-foreground",..._e(r),children:a})]}),e.jsx(ze,{placeholder:be,submitLabel:s("common_send"),promptSuggestions:K,attachedContexts:J,availableContexts:X,onAttachContext:te,onDetachContext:ae,onSubmit:ue,onPromptSuggestionClick:ge}),m&&N&&e.jsx(Qe,{duration:m.duration,onOpen:N}),e.jsx(Be,{materials:o,onMaterialClick:re,onLinkMaterialClick:se,onThumbnailError:oe,materialCardLayout:ne,downloadStates:ie,downloadErrorReasons:le,archiveDownload:ce,onDownloadMaterials:de,onDownloadAllMaterials:me,showQuizUnavailableCard:ke}),!L&&(t==null||t.attemptCount===0)&&q!==!1&&e.jsxs("div",{className:"rounded-xl border border-border bg-card/80 backdrop-blur-sm p-4 space-y-3",children:[e.jsx("p",{className:"text-base font-semibold",children:s("lecture_quiz_unattempted_title")}),e.jsxs("div",{className:"space-y-1",children:[e.jsx("p",{className:"text-sm text-secondary-foreground",children:s("lecture_quiz_unattempted_description_1")}),e.jsx("p",{className:"text-sm text-secondary-foreground",children:s("lecture_quiz_unattempted_description_2")})]}),e.jsx(P,{size:"sm",onClick:E,children:s("lecture_quiz_take_button")})]}),!L&&t!=null&&t.attemptCount>0&&e.jsxs(e.Fragment,{children:[e.jsxs("div",{className:"rounded-xl border border-border bg-card/80 backdrop-blur-sm p-4 space-y-3",children:[e.jsxs("div",{className:"flex items-center justify-between",children:[e.jsx("h3",{className:"text-sm font-semibold",children:s("lecture_quiz_section_title")}),e.jsx("span",{className:"text-xs text-muted-foreground",children:s("lecture_quiz_attempt_count",{count:t.attemptCount})})]}),e.jsxs("div",{className:"text-center space-y-1",children:[e.jsxs("div",{className:"text-3xl font-bold tabular-nums",children:[fe??0,"%"]}),e.jsx("p",{className:"text-xs text-muted-foreground",children:s("lecture_quiz_best_label",{score:t.bestScore,total:t.bestTotal})})]}),e.jsx(De,{topics:t.topics}),e.jsx("div",{className:"flex justify-end",children:e.jsx(P,{size:"sm",onClick:E,children:s("lecture_quiz_retake_button")})})]}),U.length>0&&e.jsxs("div",{children:[e.jsx("p",{className:"mb-2 text-xs font-medium text-muted-foreground",children:s("lecture_quiz_sessions_heading")}),e.jsx("div",{className:"divide-y divide-border rounded-xl border border-border bg-card/80 backdrop-blur-sm",children:U.map(i=>{const we=i.totalQuestions>0?Math.round(i.score/i.totalQuestions*100):0,F=Ce(i.createdAt,ye),Se=`${F.date} ${F.time}`;return e.jsxs("button",{className:"flex w-full cursor-pointer items-center justify-between px-4 py-3 text-start transition-colors hover:bg-muted/80 first:rounded-t-xl last:rounded-b-xl",onClick:()=>pe?.(i.sessionId),children:[e.jsxs("span",{className:"text-sm font-medium text-foreground tabular-nums",children:[s("lecture_quiz_session_score",{score:i.score,total:i.totalQuestions}),e.jsxs("span",{className:"ms-1 text-xs font-normal text-muted-foreground",children:["(",we,"%)"]})]}),e.jsx("span",{className:"text-xs text-muted-foreground",children:Se})]},i.sessionId)})})]})]}),e.jsx(Ae,{heading:s("lecture_recent_chats_heading"),chats:ee,onChatClick:he,onRenameChat:xe})]}),e.jsx("div",{className:"shrink-0 basis-8"})]})}const{expect:B,fn:Q,userEvent:z,within:Re}=__STORYBOOK_MODULE_TEST__,ia={title:"Screens/LectureScreen",component:H,tags:["autodocs"],parameters:{layout:"fullscreen"},args:{onMaterialClick:Q()},decorators:[a=>{const[r,o]=O.useState(!0);return e.jsx(Ne,{sidebarOpen:r,onToggleSidebar:()=>o(!r),sidebar:e.jsx(Ie,{...Le}),activeCourseSlug:"llm-2026s",activeLectureSlug:"lecture-02",children:e.jsx(a,{})})}]},d=[{id:"4",title:"Self-Attentionの計算手順を教えて"},{id:"5",title:"QKVの役割の違い"}],n=[{id:"mat-1",title:"講義スライド",documentType:"file",fileType:"pdf",thumbnailUrl:Me,description:"PDF · 42ページ",externalUrl:null,isIndexingSkipped:!1,downloadable:!0},{id:"mat-2",title:"Attention Is All You Need",documentType:"link",fileType:null,thumbnailUrl:null,description:"外部リンク · 論文",externalUrl:"https://arxiv.org/abs/1706.03762",isIndexingSkipped:!1,downloadable:!1},{id:"mat-3",title:"演習ノートブック",documentType:"file",fileType:"ipynb",thumbnailUrl:null,description:"Jupyter · 12セル",externalUrl:null,isIndexingSkipped:!1,downloadable:!0}],Ue=[...n,{id:"mat-4",title:"参考文献リスト",documentType:"link",fileType:null,thumbnailUrl:null,description:"外部リンク",externalUrl:"https://example.com/references",isIndexingSkipped:!0,downloadable:!1}],$=[n[0],{id:"mat-5",title:"事前読解テキスト",documentType:"file",fileType:"pdf",thumbnailUrl:null,description:"PDF · 8ページ",externalUrl:null,isIndexingSkipped:!1,downloadable:!0},n[2],{id:"mat-6",title:"補足資料",documentType:"file",fileType:"pdf",thumbnailUrl:null,description:"PDF · 3ページ",externalUrl:null,isIndexingSkipped:!1,downloadable:!0},{id:"mat-7",title:"配布不可の講義ノート",documentType:"file",fileType:"pdf",thumbnailUrl:null,description:"PDF · 15ページ",externalUrl:null,isIndexingSkipped:!1,downloadable:!1},n[1]],M={bestScore:8,bestTotal:10,attemptCount:2,topics:[{slug:"self-attention",name:"自己注意機構",correct:3,total:3},{slug:"positional-encoding",name:"位置エンコーディング",correct:2,total:2},{slug:"layer-norm",name:"層正規化",correct:1,total:2},{slug:"multi-head-attention",name:"マルチヘッド注意機構",correct:2,total:3}]},l=["この講義を要約して","重要なポイントは？","演習問題を出して"],p={args:{title:"第2回: Transformer アーキテクチャ",materials:n,quizSummary:M,chats:d,promptSuggestions:l},play:async({args:a,canvas:r})=>{await z.click(r.getByRole("button",{name:/講義スライド/})),await B(a.onMaterialClick).toHaveBeenCalledWith(B.objectContaining({id:"mat-1",documentType:"file"})),await B(Y(r.getByText("講義スライド"),r.getByText("Attention Is All You Need"))).toBe(2)}},u={args:{title:"第2回: Transformer アーキテクチャ",materials:n,quizSummary:M,materialCardLayout:!0},play:async({canvas:a})=>{await B(Y(a.getByText("講義スライド"),a.getByText("Attention Is All You Need"))).toBe(3)}},g={args:{title:"第3回: ニューラルネットワーク入門",materials:n.slice(0,2),quizSummary:null,chats:d,promptSuggestions:l}},h={args:{title:"第5回: RLHF とアラインメント",materials:[]}},x={args:{title:"第4回: ファインチューニング入門",materials:n.slice(0,2),quizSummary:{bestScore:0,bestTotal:0,attemptCount:0,topics:[]},isQuizAvailable:!0,chats:d,promptSuggestions:l}},b={args:{title:"第6回: プロンプトエンジニアリング",materials:n.slice(0,2),quizSummary:null,isQuizAvailable:!1,chats:[],promptSuggestions:l}},y={args:{title:"第8回: 理解度チェックを運用しないコースの講義",materials:n.slice(0,2),quizSummary:M,isQuizAvailable:!0,isQuizDisabled:!0,chats:d,promptSuggestions:l}},f={args:{title:"第7回: 外部リンク教材を含む講義",materials:Ue,quizSummary:null,chats:d,promptSuggestions:l}},k={args:{title:"第1回: 大規模言語モデルの基礎",materials:$,quizSummary:null,chats:d,promptSuggestions:l,onDownloadMaterials:()=>{},onDownloadAllMaterials:()=>{}}},R=["mat-1","mat-5","mat-3","mat-6"],c={title:"第1回: 大規模言語モデルの基礎",materials:$,isQuizDisabled:!0,onDownloadMaterials:Q(),onDownloadAllMaterials:Q()},w={args:{...c,archiveDownload:{phase:"downloading"}}},S={args:{...c,archiveDownload:{phase:"downloading"},downloadStates:{"mat-1":"downloading","mat-5":"queued"}}},v={args:{...c,archiveDownload:{phase:"creating_zip"}}},_={args:{...c,archiveDownload:{phase:"started",failedIds:[]}}},D={args:{...c,archiveDownload:{phase:"started",failedIds:["mat-3","mat-6"]}}},j={args:{...c,archiveDownload:{phase:"error",reason:"fetch",failedIds:R}}},T={args:{...c,archiveDownload:{phase:"error",reason:"archive",failedIds:R}}},C={args:{...c,archiveDownload:{phase:"error",reason:"too_large",failedIds:R}}};function qe(){const[a,r]=O.useState(d);return e.jsx(H,{title:"第2回: Transformer アーキテクチャ",materials:n,quizSummary:M,promptSuggestions:l,chats:a,onRenameChat:(o,m)=>r(N=>N.map(t=>t.id===o.id?{...t,title:m}:t))})}const I={render:()=>e.jsx(qe,{}),play:async({canvas:a})=>{await z.click(a.getAllByRole("button",{name:/その他の操作/})[0]),await z.click(Re(document.body).getByRole("menuitem",{name:"名前を変更"}));const r=a.getByRole("textbox",{name:/の名前を変更$/});await z.clear(r),await z.type(r,"Attentionの復習{enter}"),await B(a.getByText("Attentionの復習")).toBeVisible()}},A={globals:{locale:"en"},args:{title:"https://example.com — هندسة بنية المحول",titleLocale:"ar",materials:[]}};p.parameters={...p.parameters,docs:{...p.parameters?.docs,source:{originalSource:`{
  args: {
    title: '第2回: Transformer アーキテクチャ',
    materials: mockMaterials,
    quizSummary: mockQuizSummary,
    chats: mockChats,
    promptSuggestions: mockPromptSuggestions
  },
  play: async ({
    args,
    canvas
  }) => {
    // ファイル教材カードが button として描画され、クリックで教材ごと親へ通知される
    await userEvent.click(canvas.getByRole('button', {
      name: /講義スライド/
    }));
    await expect(args.onMaterialClick).toHaveBeenCalledWith(expect.objectContaining({
      id: 'mat-1',
      documentType: 'file'
    }));
    await expect(materialGridColumns(canvas.getByText('講義スライド'), canvas.getByText('Attention Is All You Need'))).toBe(2);
  }
}`,...p.parameters?.docs?.source},description:{story:"受験済み。「詳細を見る」と「もう一度チェックする」が表示される",...p.parameters?.docs?.description}}};u.parameters={...u.parameters,docs:{...u.parameters?.docs,source:{originalSource:`{
  args: {
    title: '第2回: Transformer アーキテクチャ',
    materials: mockMaterials,
    quizSummary: mockQuizSummary,
    materialCardLayout: true
  },
  play: async ({
    canvas
  }) => {
    await expect(materialGridColumns(canvas.getByText('講義スライド'), canvas.getByText('Attention Is All You Need'))).toBe(3);
  }
}`,...u.parameters?.docs?.source},description:{story:"新レイアウトでは、教材カードを入力欄と同じ幅の 3 列に並べる",...u.parameters?.docs?.description}}};g.parameters={...g.parameters,docs:{...g.parameters?.docs,source:{originalSource:`{
  args: {
    title: '第3回: ニューラルネットワーク入門',
    materials: mockMaterials.slice(0, 2),
    quizSummary: null,
    chats: mockChats,
    promptSuggestions: mockPromptSuggestions
  }
}`,...g.parameters?.docs?.source},description:{story:"未実施（quizSummary が null）。理解度チェックカードに「未実施」が表示され、任意性の説明文と「チェックを受ける」ボタンも表示される",...g.parameters?.docs?.description}}};h.parameters={...h.parameters,docs:{...h.parameters?.docs,source:{originalSource:`{
  args: {
    title: '第5回: RLHF とアラインメント',
    materials: []
  }
}`,...h.parameters?.docs?.source},description:{story:"コンテンツなし（新規講義）",...h.parameters?.docs?.description}}};x.parameters={...x.parameters,docs:{...x.parameters?.docs,source:{originalSource:`{
  args: {
    title: '第4回: ファインチューニング入門',
    materials: mockMaterials.slice(0, 2),
    quizSummary: {
      bestScore: 0,
      bestTotal: 0,
      attemptCount: 0,
      topics: []
    },
    isQuizAvailable: true,
    chats: mockChats,
    promptSuggestions: mockPromptSuggestions
  }
}`,...x.parameters?.docs?.source},description:{story:"is_quiz_available = true: 未実施でクリック可能。開始画面に遷移する前に任意性（宿題ではない・修了要件に影響しない）の説明文が表示される",...x.parameters?.docs?.description}}};b.parameters={...b.parameters,docs:{...b.parameters?.docs,source:{originalSource:`{
  args: {
    title: '第6回: プロンプトエンジニアリング',
    materials: mockMaterials.slice(0, 2),
    quizSummary: null,
    isQuizAvailable: false,
    chats: [],
    promptSuggestions: mockPromptSuggestions
  }
}`,...b.parameters?.docs?.source},description:{story:"is_quiz_available = false: 準備中、クリック不可",...b.parameters?.docs?.description}}};y.parameters={...y.parameters,docs:{...y.parameters?.docs,source:{originalSource:`{
  args: {
    title: '第8回: 理解度チェックを運用しないコースの講義',
    materials: mockMaterials.slice(0, 2),
    quizSummary: mockQuizSummary,
    isQuizAvailable: true,
    isQuizDisabled: true,
    chats: mockChats,
    promptSuggestions: mockPromptSuggestions
  }
}`,...y.parameters?.docs?.source},description:{story:"コースが理解度チェックを使わない設定なら、講義単位の「準備中」と違い関連 UI を一切出さない",...y.parameters?.docs?.description}}};f.parameters={...f.parameters,docs:{...f.parameters?.docs,source:{originalSource:`{
  args: {
    title: '第7回: 外部リンク教材を含む講義',
    materials: mockMaterialsWithSkipped,
    quizSummary: null,
    chats: mockChats,
    promptSuggestions: mockPromptSuggestions
  }
}`,...f.parameters?.docs?.source},description:{story:"Notion 以外の外部 URL の教材はインデックス化されず、質問に対応していない旨のサブラベルが出る",...f.parameters?.docs?.description}}};k.parameters={...k.parameters,docs:{...k.parameters?.docs,source:{originalSource:`{
  args: {
    title: '第1回: 大規模言語モデルの基礎',
    materials: mockDownloadableMaterials,
    quizSummary: null,
    chats: mockChats,
    promptSuggestions: mockPromptSuggestions,
    onDownloadMaterials: () => {},
    onDownloadAllMaterials: () => {}
  }
}`,...k.parameters?.docs?.source},description:{story:"ダウンロードが許可されたファイル教材だけ右端にボタンが出る。状態ごとの見え方は LectureMaterialSection を参照",...k.parameters?.docs?.description}}};w.parameters={...w.parameters,docs:{...w.parameters?.docs,source:{originalSource:`{
  args: {
    ...bulkDownloadArgs,
    archiveDownload: {
      phase: 'downloading'
    }
  }
}`,...w.parameters?.docs?.source},description:{story:"一括の教材取得中は対象の個別保存を止めて理由を伝えるが、外部リンクは開ける",...w.parameters?.docs?.description}}};S.parameters={...S.parameters,docs:{...S.parameters?.docs,source:{originalSource:`{
  args: {
    ...bulkDownloadArgs,
    archiveDownload: {
      phase: 'downloading'
    },
    downloadStates: {
      'mat-1': 'downloading',
      'mat-5': 'queued'
    }
  }
}`,...S.parameters?.docs?.source},description:{story:"先に押した個別保存の表示を保ち、一括対象から重複して保存を開始しない",...S.parameters?.docs?.description}}};v.parameters={...v.parameters,docs:{...v.parameters?.docs,source:{originalSource:`{
  args: {
    ...bulkDownloadArgs,
    archiveDownload: {
      phase: 'creating_zip'
    }
  }
}`,...v.parameters?.docs?.source},description:{story:"ZIP 作成中は一括ボタンで知らせ、対象の個別保存は止めたままにする",...v.parameters?.docs?.description}}};_.parameters={..._.parameters,docs:{..._.parameters?.docs,source:{originalSource:`{
  args: {
    ...bulkDownloadArgs,
    archiveDownload: {
      phase: 'started',
      failedIds: []
    }
  }
}`,..._.parameters?.docs?.source},description:{story:"ZIP 保存をブラウザへ渡したことを知らせる。保存完了とは表示しない",..._.parameters?.docs?.description}}};D.parameters={...D.parameters,docs:{...D.parameters?.docs,source:{originalSource:`{
  args: {
    ...bulkDownloadArgs,
    archiveDownload: {
      phase: 'started',
      failedIds: ['mat-3', 'mat-6']
    }
  }
}`,...D.parameters?.docs?.source},description:{story:"一部失敗では成功分の ZIP 保存を開始し、含まれなかった教材名をダイアログで知らせる",...D.parameters?.docs?.description}}};j.parameters={...j.parameters,docs:{...j.parameters?.docs,source:{originalSource:`{
  args: {
    ...bulkDownloadArgs,
    archiveDownload: {
      phase: 'error',
      reason: 'fetch',
      failedIds: bulkTargetIds
    }
  }
}`,...j.parameters?.docs?.source},description:{story:"全件取得に失敗したら、保存を開始していないことと教材名を知らせる",...j.parameters?.docs?.description}}};T.parameters={...T.parameters,docs:{...T.parameters?.docs,source:{originalSource:`{
  args: {
    ...bulkDownloadArgs,
    archiveDownload: {
      phase: 'error',
      reason: 'archive',
      failedIds: bulkTargetIds
    }
  }
}`,...T.parameters?.docs?.source},description:{story:"取得後の ZIP 作成・保存準備に失敗したら、ZIP を保存できなかったことを知らせる",...T.parameters?.docs?.description}}};C.parameters={...C.parameters,docs:{...C.parameters?.docs,source:{originalSource:`{
  args: {
    ...bulkDownloadArgs,
    archiveDownload: {
      phase: 'error',
      reason: 'too_large',
      failedIds: bulkTargetIds
    }
  }
}`,...C.parameters?.docs?.source},description:{story:"合計 100MB を超えたら保存を開始せずに知らせ、追加の保存操作は置かない",...C.parameters?.docs?.description}}};I.parameters={...I.parameters,docs:{...I.parameters?.docs,source:{originalSource:`{
  render: () => <RenameChatStory />,
  play: async ({
    canvas
  }) => {
    await userEvent.click(canvas.getAllByRole('button', {
      name: /その他の操作/
    })[0]);
    await userEvent.click(within(document.body).getByRole('menuitem', {
      name: '名前を変更'
    }));
    const input = canvas.getByRole('textbox', {
      name: /の名前を変更$/
    });
    await userEvent.clear(input);
    await userEvent.type(input, 'Attentionの復習{enter}');
    await expect(canvas.getByText('Attentionの復習')).toBeVisible();
  }
}`,...I.parameters?.docs?.source}}};A.parameters={...A.parameters,docs:{...A.parameters?.docs,source:{originalSource:`{
  globals: {
    locale: 'en'
  },
  args: {
    title: 'https://example.com — هندسة بنية المحول',
    titleLocale: 'ar',
    materials: []
  }
}`,...A.parameters?.docs?.source},description:{story:"URL で始まるアラビア語の講義名も、アラビア語の本文方向で表示される。",...A.parameters?.docs?.description}}};const la=["WithQuizResult","MaterialCardLayout","NoQuizResult","Empty","QuizAvailableNotTaken","QuizNotAvailable","QuizDisabledCourse","WithSkippedMaterial","MaterialDownload","BulkDownloadInProgress","BulkDownloadWaiting","BulkDownloadCreatingZip","BulkDownloadStarted","BulkDownloadPartialFailure","BulkDownloadAllFailed","BulkDownloadArchiveFailed","BulkDownloadTooLarge","RenameChat","ArabicUrlLeadingTitle"];export{A as ArabicUrlLeadingTitle,j as BulkDownloadAllFailed,T as BulkDownloadArchiveFailed,v as BulkDownloadCreatingZip,w as BulkDownloadInProgress,D as BulkDownloadPartialFailure,_ as BulkDownloadStarted,C as BulkDownloadTooLarge,S as BulkDownloadWaiting,h as Empty,u as MaterialCardLayout,k as MaterialDownload,g as NoQuizResult,x as QuizAvailableNotTaken,y as QuizDisabledCourse,b as QuizNotAvailable,I as RenameChat,p as WithQuizResult,f as WithSkippedMaterial,la as __namedExportsOrder,ia as default};

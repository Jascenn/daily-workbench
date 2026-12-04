/* 两个官网页面共用同一份明暗偏好。 */
function toggleSiteTheme(){
  const cur = document.documentElement.getAttribute("data-theme")==="dark" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", cur);
  document.getElementById("themeBtn").textContent = cur==="dark" ? "浅色" : "深色";
  try{ localStorage.setItem("site_theme", cur); }catch(e){}
}
(function(){
  try{
    const saved = localStorage.getItem("site_theme");
    const init = saved || (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    if(init==="dark"){
      document.documentElement.setAttribute("data-theme","dark");
      document.getElementById("themeBtn").textContent = "浅色";
    }
  }catch(e){}
})();

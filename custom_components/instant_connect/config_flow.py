import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from .const import DOMAIN, CONF_EMAIL, CONF_PASSWORD

class FrescoConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Fresco KitchenOS."""
    
    VERSION = 1

    async def async_step_user(self, user_input=None):
        """Handle the initial step where the user enters credentials."""
        errors = {}

        if user_input is not None:
            # Here we will eventually test the login to make sure the password is correct
            # For now, we will just save the credentials and create the integration entry
            return self.async_create_entry(
                title=f"Instant Pot ({user_input[CONF_EMAIL]})", 
                data=user_input
            )

        # This draws the UI form
        data_schema = vol.Schema({
            vol.Required(CONF_EMAIL): str,
            vol.Required(CONF_PASSWORD): str,
        })

        return self.async_show_form(
            step_id="user", 
            data_schema=data_schema, 
            errors=errors
        )
